"""Stage-5b supply layer: 2026-12-07 M02 composite, M03 entry, DF-07.

Scope is exactly the narrow-seed internal acceptance day 2026-12-07
(Mira #15 7722484092, 7723304990): 5432 is read through the SELECT-only
M01 adapter, nothing here writes a database by itself, and the only
save-shaped outputs are assembled requests plus one explicit delegation
to the stage-2 ``run_m02_day`` for the integration root.  CURRENT_READ
throughout, never PIT.  No mock, no fallback, no default backfill:
missing facts stay UNKNOWN and unknown is never counted as zero.

Mira D1-D10 approved (#15 7723940078); the approved literals are:

- D2 (DF-07 board code table): ``SSE_BOARD_CODE_TABLE-v1`` is approved
  for the 5b internal acceptance day 2026-12-07 only, evidence bound to
  version + content SHA.  ``board_code_table`` stays an explicit
  optional parameter defaulting to ``None`` in this supply layer; the
  5b assembly passes the approved table explicitly.  Without it SSE
  main-board identity is unproven and those rows stay UNKNOWN; SZSE
  identity remains unproven either way.
- D4 (M03 window_start): pinned to 2025-09-29
  (``M03_WINDOW_START``); ``compute_stage5b_m03`` refuses any other
  window.
- D7 (M02 hard anchor): composite only.  This module never calls the
  stage-2 equity daily anchor and no ``EQUITY_DAILY_ANCHOR`` is run.
- D8 (CURRENT_READ double-run drift): every supply read carries a
  per-source content hash so the assembly root can stop and register
  drift instead of calling a new version idempotent.

DF-06b has no producer, table or batch; nothing here splices a mainline
price series out of per-stock M03 objects.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, is_dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from typing import Any, Mapping, Sequence

from core.contracts.m01 import (
    Df07LimitFactRow, Df07LimitFactsSnapshot, Diagnostic, Scope,
)
from core.contracts.m02 import MarketEnvironmentComposite, MarketEnvironmentRequest
from engines.market_state_engine.m01_facts import (
    Board, df07_limit_ratio, df07_price_limits, tushare_large_net,
)
from engines.market_state_engine.m02_market_env import run_market_environment
from runtime.e2e_stage2_common import stage2_context
from runtime.e2e_stage2_m02m04 import (
    M02_INDEX_IDS, build_m02_save_request, run_m02_day,
)
from runtime.e2e_stage5a_m03 import (
    STAGE5B_M03_PURPOSE, STAGE5B_M03_SPEC, Stage5aM03Computation,
    compute_stage5a_m03,
)
from source_adapters.market.m01_postgres import (
    BoardCodeTableBinding, PostgresM01Adapter, psycopg2_connection_factory,
)

TRADE_DATE = date(2026, 12, 7)
SEED_DATE = date(2026, 12, 4)
CUTOFF_AT = datetime(2026, 12, 7, 23, 59, 59,
                     tzinfo=timezone(timedelta(hours=8)))
ISOLATED_SCHEMA = "e2e_20261207_stage5b_seed_internal_r2"
PURPOSE = "E2E_STAGE5B_20261207_SEED_INTERNAL"
M03_PURPOSE = STAGE5B_M03_PURPOSE
# The M01 adapter purpose whitelist is a constructor argument
# (m01_postgres.py PostgresM01Adapter.__init__), not a file literal, so
# synchronising it means constructing the adapter with exactly this set.
ALLOWED_ALL_PURPOSES = frozenset({PURPOSE, M03_PURPOSE})
ADAPTER_VERSION = "e2e-stage5b-supply-v1"
SOURCE_DSN = "dbname=stock_data_test host=127.0.0.1 port=5432"
DF07_CALENDAR_OBSERVABLE_FROM = date(2025, 9, 1)
# D4 approved (7723940078): window_start pinned.  Changing the window
# changes the RS cross-section and every M03 digest.
M03_WINDOW_START = date(2025, 9, 29)

CURRENT_READ_DISCLOSURES = (
    "CURRENT_READ_NOT_PIT_NOT_THEN_VISIBLE",
    "INDEX_399001_399006_CREATED_2026-12-08_AFTER_CUTOFF_SEVEN_INDICES_UPDATED_2026-12-14",
    "EXCEPT_MONEYFLOW_AVAILABLE_AT_ROWS_ARE_NOT_CUTOFF_TRUNCATED",
    "CALENDAR_SSE_ONLY_SZSE_BSE_UNPROVEN",
    "CALENDAR_WINDOW_FROM_2025-09-01_FIRST_DAY_CONFLICT_PREVIOUS_OPEN_QUALITY_AS_READ",
    "MISSING_BAR_NOT_PROVEN_HALT",
    "DF06B_NO_SUPPLY_NOT_SPLICED_FROM_PER_STOCK_M03",
)


class Stage5bSupplyBlocked(RuntimeError):
    """Whole-supply fail-closed state; never downgraded to a partial run."""


def stage5b_m01() -> PostgresM01Adapter:
    """Real SELECT-only 5432 adapter with the 5b purpose whitelist."""
    return PostgresM01Adapter(psycopg2_connection_factory(SOURCE_DSN),
                              allowed_all_purposes=ALLOWED_ALL_PURPOSES)


# ---------------------------------------------------------------------------
# Per-source content hashes (D8 drift detection)
# ---------------------------------------------------------------------------

def _canonical(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return _canonical(asdict(value))
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        return (value.astimezone(timezone.utc).isoformat()
                if value.tzinfo else value.isoformat())
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): _canonical(v) for k, v in sorted(value.items())}
    if isinstance(value, (tuple, list)):
        return [_canonical(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_canonical(v) for v in value)
    return value


def source_content_hash(kind: str, rows: Sequence[Any], *,
                        quality: str | None = None,
                        diagnostics: Sequence[Diagnostic] = ()) -> str:
    """SHA-256 over kind, trade date, quality, rows and diagnostics.

    Rows are hashed in the order the read port returned them (the ports
    order deterministically); no run_id, read time or wall clock enters,
    so a changed hash between two runs is source drift, not run noise.
    """
    payload = {
        "kind": kind, "trade_date": TRADE_DATE.isoformat(),
        "quality": quality, "rows": _canonical(list(rows)),
        "diagnostics": _canonical(list(diagnostics)),
    }
    return hashlib.sha256(json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# M02 composite (D7: composite only, no hard anchor)
# ---------------------------------------------------------------------------

def stage5b_m02_context(*, run_id: str, correlation_id: str):
    """M02 context identical in shape to the stage-2 ``run_m02_day`` one.

    The stage-2 M02 principal also lists the equity-anchor kind; this
    module never produces that kind (D7 composite only), it only reuses the
    proven context so an assembled save request matches the request
    ``run_m02_day`` would build for the same composite.
    """
    return stage2_context("M02", run_id=run_id, correlation_id=correlation_id,
                          trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT,
                          purpose=PURPOSE)


def run_stage5b_m02_composite(m01: Any, *, run_id: str):
    """Real 2026-12-07 M02 engine run, zero writes (``m12=None``).

    Same request literals as ``run_m02_day``: seven indices,
    CURRENT_READ, ``market_scope=None``.  Save status therefore stays
    NOT_ATTEMPTED; persisting is the integration root's explicit step.
    """
    request = MarketEnvironmentRequest(
        trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT, index_ids=M02_INDEX_IDS,
        purpose=PURPOSE, run_id=run_id, rule_version="M02-v0.3",
        strict_pit=False, market_scope=None, input_snapshot_refs=(),
        live_context=None)
    return run_market_environment(request, m01=m01, m12=None,
                                  allow_current_read=True)


def build_stage5b_m02_save_request(payload: MarketEnvironmentComposite, *,
                                   run_id: str, correlation_id: str):
    """Assemble (never send) the composite save request for 2026-12-07."""
    if payload.trade_date != TRADE_DATE or payload.cutoff_at != CUTOFF_AT:
        raise ValueError("M02 composite is not the 2026-12-07 stage5b sample")
    return build_m02_save_request(
        payload, context=stage5b_m02_context(run_id=run_id,
                                             correlation_id=correlation_id))


def run_stage5b_m02_day(*, service: Any, m01: Any, run_id: str,
                        correlation_id: str):
    """Integration entry: stage-2 ``run_m02_day`` on the 5b literals.

    Composite only (D7 approved, 7723940078): no equity daily hard
    anchor is run, requested or implied by this interface.
    """
    return run_m02_day(service=service, m01=m01, run_id=run_id,
                       correlation_id=correlation_id, trade_date=TRADE_DATE,
                       cutoff_at=CUTOFF_AT, purpose=PURPOSE)


def m02_supply_summary(output: Any) -> dict[str, Any]:
    """Measured counts from one composite run; no expected numbers."""
    p = output.composite
    if p is None:
        return {"composite": None,
                "save_status": output.save_status.value,
                "audit_failure_code": output.audit_record.failure_code,
                "diagnostics": [d.code for d in output.audit_record.diagnostics]}
    return {
        "trade_date": p.trade_date.isoformat(),
        "cutoff_at": p.cutoff_at.isoformat(),
        "composite_status": p.composite_status.value,
        "digest_publish_eligibility": p.digest_publish_eligibility.value,
        "result_usage": p.result_usage.value,
        "save_status": output.save_status.value,
        "content_digest": p.content_digest,
        "e01": {"status": p.e01.status.value,
                "fields": len(p.e01.f01_fields),
                "field_status": dict(Counter(f.status.value
                                             for f in p.e01.f01_fields))},
        "e02": {"status": p.e02.status.value, "advance": p.e02.advance_count,
                "decline": p.e02.decline_count, "flat": p.e02.flat_count,
                "known": p.e02.known_count, "unknown": p.e02.unknown_count,
                "scope_complete": p.e02.scope_complete},
        "e05": {"status": p.e05.status.value,
                "big_loss_count": p.e05.big_loss_count,
                "known": p.e05.known_count},
        "e08": {"status": p.e08.status.value,
                "large_net_total_yuan": (format(p.e08.tushare_large_net_total_yuan, "f")
                                         if p.e08.tushare_large_net_total_yuan is not None
                                         else None),
                "valid": p.e08.tushare_valid_stock_count,
                "missing": p.e08.tushare_missing_stock_count,
                "post_cutoff": p.e08.tushare_excluded_post_cutoff_count,
                "source_versions": list(p.e08.tushare_source_versions)},
        "provenance": [{"capability_id": s.capability_id, "source": s.source,
                        "read_semantics": s.read_semantics,
                        "row_count": s.row_count,
                        "input_quality": s.input_quality.value}
                       for s in p.provenance.input_sources],
        "deferred_gaps": len(p.deferred_gaps),
        "disclosures": list(CURRENT_READ_DISCLOSURES),
        "hard_anchor": "NOT_RUN_D7_COMPOSITE_ONLY",
    }


# ---------------------------------------------------------------------------
# M03 entry (closed sample; D4 window pinned 2025-09-29)
# ---------------------------------------------------------------------------

def compute_stage5b_m03(m01: Any, *, window_start: date) -> Stage5aM03Computation:
    """2026-12-07 M03 computation through the closed sample spec.

    D4 approved (7723940078): ``window_start`` must equal the pinned
    ``M03_WINDOW_START`` (2025-09-29); any other window is refused.
    Non-SSE names enter the RS cross-section only and get no M03
    object; no MA is self-computed for them.
    """
    if window_start != M03_WINDOW_START:
        raise ValueError(
            f"D4 pins M03 window_start={M03_WINDOW_START.isoformat()}; "
            f"refusing {window_start.isoformat()}")
    return compute_stage5a_m03(m01, window_start=window_start,
                               trade_date=STAGE5B_M03_SPEC.trade_date,
                               cutoff_at=STAGE5B_M03_SPEC.cutoff_at)


# ---------------------------------------------------------------------------
# DF-07 multi-day window and per-stock derivation
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Df07StockFact:
    stock_id: str
    df07_status: str                 # COMPLETE / UNKNOWN (derived fact)
    t_status: str                    # raw T row status, or MISSING_ROW
    is_limit_up_t: bool | None
    is_limit_down_t: bool | None
    is_limit_up_t_minus_1: bool | None
    streak_days: int | None
    lu_count_6d: int | None          # known limit-up lower bound
    lu_window_6d_has_unknown: bool | None
    lu_count_7d: int | None
    lu_window_7d_has_unknown: bool | None
    broken_board_status: str         # TRUE / FALSE / UNKNOWN
    board: str | None
    is_st: bool | None
    has_bar: bool | None
    close: Decimal | None
    pre_close: Decimal | None
    list_date: date | None
    reason_codes: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class Df07Window:
    status: str                      # COMPLETE / BLOCKED / FAILED
    trade_date: date
    snapshots: tuple[Df07LimitFactsSnapshot, ...]   # descending, T first
    facts: tuple[Df07StockFact, ...]
    calendar_quality: str
    calendar_diagnostics: tuple[Diagnostic, ...]
    calendar_open_days: tuple[date, ...]            # descending
    calendar_basis: str | None
    board_code_table_ref: str | None
    high_rows: tuple[Any, ...]
    source_hashes: Mapping[str, str]
    diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def evidence_refs(self) -> tuple[str, ...]:
        return tuple(sorted(
            f"m01:df07:{s.trade_date.isoformat()}:{s.content_hash}"
            for s in self.snapshots if s.content_hash))


def _day_state(status: str, row: Df07LimitFactRow | None, *,
               trade_date: date, list_date: date | None) -> tuple[str, tuple[str, ...]]:
    """LU / NON / NA / PRE_LISTING / UNKNOWN, stage-5a state machine.

    Board proof comes from the DF-07 row itself (adapter-proven board,
    or the explicit caller table), so SZSE/BSE rows are judged by the
    same machine instead of a SSE-only classifier.
    """
    if status != "COMPLETE":
        return "UNKNOWN", ("MISSING_ROW",)
    if row is None:
        if list_date is not None and trade_date < list_date:
            return "PRE_LISTING", ("MISSING_ROW",)
        return "UNKNOWN", ("MISSING_ROW",)
    if row.status == "LIMIT_UP":
        return "LU", tuple(row.reason_codes)
    if row.status in ("NORMAL", "LIMIT_DOWN"):
        return "NON", tuple(row.reason_codes)
    if row.status == "NOT_APPLICABLE":
        if row.board is not None and row.list_date is not None:
            return "NA", (f"NOT_APPLICABLE: new-listing no-limit period "
                          f"{trade_date.isoformat()} board={row.board} "
                          f"list_date={row.list_date.isoformat()}",)
        return "UNKNOWN", ("LISTING_UNKNOWN",)
    return "UNKNOWN", tuple(row.reason_codes) or ("MISSING_ROW",)


def _broken_board(stock_id: str, row: Df07LimitFactRow | None,
                  high_row: Any | None) -> tuple[str, Diagnostic | None]:
    """Same-source high vs the DF-07 board/ST regime limit price.

    Provable only when board, bar, close, pre_close, high and the limit
    ratio are all present and the two reads agree on close; anything
    less is UNKNOWN, and a source contradiction is named, not picked.
    """
    if row is None or not row.has_bar or row.board is None \
            or row.status == "NOT_APPLICABLE" or row.close is None \
            or row.pre_close is None or row.pre_close <= 0:
        return "UNKNOWN", None
    if high_row is None or high_row.high is None:
        return "UNKNOWN", None
    if high_row.close != row.close:
        return "UNKNOWN", Diagnostic(
            "BROKEN_BOARD_SOURCE_MISMATCH",
            f"df07_close={row.close} high_row_close={high_row.close} "
            f"source={high_row.source_name}",
            field="broken_board_status", key=(stock_id,))
    try:
        board = Board(row.board)
    except ValueError:
        return "UNKNOWN", Diagnostic(
            "DF07_BOARD_LITERAL_UNRECOGNISED", f"board={row.board!r}",
            field="board", key=(stock_id,))
    ratio = df07_limit_ratio(board, row.is_st, row.trade_date)
    if ratio is None:
        return "UNKNOWN", None
    up, _down = df07_price_limits(row.pre_close, ratio)
    return ("TRUE" if high_row.high >= up and row.close < up else "FALSE"), None


def derive_df07_stock_fact(
        stock_id: str,
        days: Sequence[tuple[date, str, Df07LimitFactRow | None]],
        *, high_row: Any | None = None,
        evidence_refs: tuple[str, ...] = (),
        calendar_exhausted: bool = False) -> Df07StockFact:
    """One stock from descending open days (days[0] is T, at least 7).

    Streak is exact or the derived DF-07 fact is UNKNOWN (no lower-bound
    streak); 6/7-day counts are known limit-up lower bounds with an
    explicit unknown flag, kept when T/T-1 are judgable even if an
    earlier unknown voids the streak, and None when T or T-1 is not
    judgable.  Unknown is never counted as zero.  The raw T status is
    always carried so breadth denominators can separate known, unknown
    and not-applicable.
    """
    if len(days) < 7 or [d[0] for d in days] != sorted(
            (d[0] for d in days), reverse=True):
        raise ValueError("days must be at least 7 descending SSE open days")
    t_row = days[0][2]
    list_date = t_row.list_date if t_row is not None else None
    states = [_day_state(status, row, trade_date=day, list_date=list_date)
              for day, status, row in days]
    diagnostics: list[Diagnostic] = []
    for (day, _status, _row), (state, reasons) in zip(days, states):
        if state in ("UNKNOWN", "NA", "PRE_LISTING"):
            diagnostics.extend(Diagnostic(
                "DF07_DAY_UNKNOWN" if state == "UNKNOWN" else f"DF07_DAY_{state}",
                f"{reason} {day.isoformat()}", field="df07_limit_status",
                key=(stock_id, day)) for reason in reasons)

    def judgable(state: str) -> bool:
        return state in ("LU", "NON", "NA")

    t_state, prev_state = states[0][0], states[1][0]
    df07_status = "UNKNOWN"
    is_t = is_down = is_prev = None
    streak: int | None = None
    counts: tuple[int | None, bool | None, int | None, bool | None] = (
        None, None, None, None)
    if t_state in ("LU", "NON") and judgable(prev_state):
        def lower(n: int) -> int:
            return sum(s == "LU" for s, _ in states[:n])

        def has_unknown(n: int) -> bool:
            return any(s in ("UNKNOWN", "PRE_LISTING") for s, _ in states[:n])
        counts = (lower(6), has_unknown(6), lower(7), has_unknown(7))
        if not counts[3] and counts[2] not in (counts[0], counts[0] + 1):
            raise ValueError(f"6/7-day cross-window contradiction for {stock_id}")
        is_t = t_state == "LU"
        is_down = t_row is not None and t_row.status == "LIMIT_DOWN"
        is_prev = prev_state == "LU"
        if t_state == "NON":
            streak = 0
        elif prev_state in ("NON", "NA"):
            streak = 1
        else:
            run = 0
            for state, _reasons in states:
                if state == "LU":
                    run += 1
                    continue
                if state in ("NON", "NA", "PRE_LISTING"):
                    streak = run
                break
            else:
                if not calendar_exhausted \
                        and days[-1][0] > DF07_CALENDAR_OBSERVABLE_FROM:
                    raise ValueError(
                        f"streak chain for {stock_id} still open at "
                        f"{days[-1][0]}; fetch earlier open days")
                diagnostics.append(Diagnostic(
                    "STREAK_COVERAGE_EXHAUSTED_2025-09-01",
                    "calendar observable bound reached with chain open",
                    field="streak_days", key=(stock_id,)))
        if streak is not None:
            df07_status = "COMPLETE"
        else:
            is_t = is_down = is_prev = None
    broken, broken_diag = _broken_board(stock_id, t_row, high_row)
    if broken_diag is not None:
        diagnostics.append(broken_diag)
        if broken_diag.code == "BROKEN_BOARD_SOURCE_MISMATCH":
            df07_status = "UNKNOWN"
            is_t = is_down = is_prev = streak = None
            counts = (None, None, None, None)
    return Df07StockFact(
        stock_id=stock_id, df07_status=df07_status,
        t_status=t_row.status if t_row is not None else "MISSING_ROW",
        is_limit_up_t=is_t, is_limit_down_t=is_down,
        is_limit_up_t_minus_1=is_prev, streak_days=streak,
        lu_count_6d=counts[0], lu_window_6d_has_unknown=counts[1],
        lu_count_7d=counts[2], lu_window_7d_has_unknown=counts[3],
        broken_board_status=broken,
        board=t_row.board if t_row is not None else None,
        is_st=t_row.is_st if t_row is not None else None,
        has_bar=t_row.has_bar if t_row is not None else None,
        close=t_row.close if t_row is not None and t_row.has_bar else None,
        pre_close=t_row.pre_close if t_row is not None else None,
        list_date=list_date,
        reason_codes=tuple(t_row.reason_codes) if t_row is not None else (),
        evidence_refs=tuple(sorted(set(evidence_refs))),
        diagnostics=tuple(diagnostics))


def read_stage5b_df07_window(
        m01: Any, *, board_code_table: BoardCodeTableBinding | None = None,
        calendar_from: date = DF07_CALENDAR_OBSERVABLE_FROM) -> Df07Window:
    """Multi-day DF-07 direct read in one read-only transaction.

    ``board_code_table=None`` (the default) passes no table: SSE
    main-board identity stays unproven and UNKNOWN.  Only an explicit
    caller-supplied approved table is forwarded, and its ref then enters
    every snapshot hash preimage inside the adapter.  The calendar is
    SSE only; reading from 2025-09-01 drops the first day with
    CONFLICT_PREVIOUS_OPEN and the quality is carried exactly as read,
    never relabelled OK.
    """
    with m01.read_only_transaction() as connection:
        calendar = m01.read_calendar(
            exchange="SSE", start_date=calendar_from, end_date=TRADE_DATE,
            purpose=PURPOSE, connection=connection)
        open_days = tuple(sorted(
            (r.trade_date for r in calendar.rows if r.is_open), reverse=True))
        if not open_days or open_days[0] != TRADE_DATE or len(open_days) < 7:
            return Df07Window(
                status="BLOCKED", trade_date=TRADE_DATE, snapshots=(), facts=(),
                calendar_quality=calendar.quality,
                calendar_diagnostics=tuple(calendar.diagnostics),
                calendar_open_days=open_days, calendar_basis=None,
                board_code_table_ref=(board_code_table.ref
                                      if board_code_table else None),
                high_rows=(), source_hashes={
                    "calendar": source_content_hash(
                        "calendar", calendar.rows, quality=calendar.quality,
                        diagnostics=calendar.diagnostics)},
                diagnostics=(Diagnostic(
                    "DF07_CALENDAR_INSUFFICIENT",
                    f"SSE calendar does not supply T plus 6 open days: "
                    f"quality={calendar.quality} days={open_days[:8]}"),))
        snapshots: list[Df07LimitFactsSnapshot] = []

        def fetch(day: date) -> Df07LimitFactsSnapshot:
            snap = m01.read_df07_limit_facts(
                trade_date=day, purpose=PURPOSE, connection=connection,
                board_code_table=board_code_table)
            if snap.trade_date != day:
                raise Stage5bSupplyBlocked(f"DF-07 echo mismatch for {day}")
            snapshots.append(snap)
            return snap

        for day in open_days[:7]:
            fetch(day)
        window_status = ("FAILED" if any(s.status == "FAILED" for s in snapshots)
                         else "COMPLETE" if all(s.status == "COMPLETE"
                                                for s in snapshots)
                         else "BLOCKED")
        high_rows: tuple[Any, ...] = ()
        if window_status == "COMPLETE":
            universe = tuple(r.stock_id for r in snapshots[0].rows)
            while len(snapshots) < len(open_days):
                by_day = [{r.stock_id: r for r in s.rows} for s in snapshots]
                if not any(all((by_day[i].get(sid) is not None
                                and by_day[i][sid].status == "LIMIT_UP")
                               for i in range(len(snapshots)))
                           for sid in universe):
                    break
                fetch(open_days[len(snapshots)])
            high_rows = m01.read_df07_high_rows(
                trade_date=TRADE_DATE, purpose=PURPOSE, connection=connection)
    facts: tuple[Df07StockFact, ...] = ()
    if window_status == "COMPLETE":
        by_day = [{r.stock_id: r for r in s.rows} for s in snapshots]
        highs = {r.stock_id: r for r in high_rows}
        derived = []
        for stock_id in (r.stock_id for r in snapshots[0].rows):
            all_days = tuple((s.trade_date, s.status, by_day[i].get(stock_id))
                             for i, s in enumerate(snapshots))
            list_date = all_days[0][2].list_date if all_days[0][2] else None
            states = [_day_state(status, row, trade_date=day,
                                 list_date=list_date)[0]
                      for day, status, row in all_days]
            consumed = 7
            while consumed < len(all_days) and all(
                    state == "LU" for state in states[:consumed]):
                consumed += 1
            derived.append(derive_df07_stock_fact(
                stock_id, all_days[:consumed], high_row=highs.get(stock_id),
                evidence_refs=tuple(
                    f"m01:df07:{s.trade_date.isoformat()}:{s.content_hash}"
                    for s in snapshots[:consumed] if s.content_hash),
                calendar_exhausted=len(snapshots) >= len(open_days)))
        facts = tuple(derived)
    return Df07Window(
        status=window_status, trade_date=TRADE_DATE,
        snapshots=tuple(snapshots), facts=facts,
        calendar_quality=calendar.quality,
        calendar_diagnostics=tuple(calendar.diagnostics),
        calendar_open_days=open_days,
        calendar_basis=snapshots[0].calendar_basis if snapshots else None,
        board_code_table_ref=board_code_table.ref if board_code_table else None,
        high_rows=tuple(high_rows),
        source_hashes={
            "calendar": source_content_hash(
                "calendar", calendar.rows, quality=calendar.quality,
                diagnostics=calendar.diagnostics),
            **{f"df07:{s.trade_date.isoformat()}": s.content_hash
               for s in snapshots if s.content_hash},
            "df07_high_rows": source_content_hash("df07_high_rows", high_rows),
        },
        diagnostics=tuple(d for s in snapshots for d in s.diagnostics))


def df07_supply_summary(window: Df07Window) -> dict[str, Any]:
    t_rows = window.snapshots[0].rows if window.snapshots else ()
    return {
        "status": window.status,
        "board_code_table_ref": window.board_code_table_ref,
        "calendar_quality": window.calendar_quality,
        "calendar_diagnostic_codes": [d.code for d in window.calendar_diagnostics],
        "calendar_basis": window.calendar_basis,
        "open_days": [d.isoformat() for d in window.calendar_open_days[:10]],
        "snapshot_days": [s.trade_date.isoformat() for s in window.snapshots],
        "snapshot_status": [s.status for s in window.snapshots],
        "t_rows": len(t_rows),
        "t_status_by_suffix": {
            suffix: dict(Counter(r.status for r in t_rows
                                 if r.stock_id.endswith(suffix)))
            for suffix in (".SH", ".SZ", ".BJ")},
        "t_reason_codes": dict(Counter(c for r in t_rows for c in r.reason_codes)),
        "t_no_bar": sum(1 for r in t_rows if not r.has_bar),
        "facts": len(window.facts),
        "fact_status": dict(Counter(f.df07_status for f in window.facts)),
        "broken_board": dict(Counter(f.broken_board_status for f in window.facts)),
        "streaks": dict(Counter(f.streak_days for f in window.facts
                                if f.streak_days)),
        "high_rows": len(window.high_rows),
        "source_hashes": dict(window.source_hashes),
    }


# ---------------------------------------------------------------------------
# Daily / basic / moneyflow real reads, merged per stock
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StockSupplyFact:
    stock_id: str
    df07: Df07StockFact | None
    daily: Any | None
    basic: Any | None
    moneyflow: Any | None
    tushare_large_net_yuan: Decimal | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class Stage5bStockSupply:
    trade_date: date
    df07: Df07Window
    daily: Any
    basic: Any
    moneyflow: Any
    facts: Mapping[str, StockSupplyFact]
    source_hashes: Mapping[str, str]
    disclosures: tuple[str, ...] = CURRENT_READ_DISCLOSURES


def merge_stock_supply(df07: Df07Window, daily: Any, basic: Any,
                       moneyflow: Any) -> Mapping[str, StockSupplyFact]:
    """Per-stock merge over the union of the four real reads.

    A stock absent from a leg keeps ``None`` for that leg plus a named
    diagnostic; moneyflow is consumable only when ``available_at`` is
    present and not after the cutoff (the one cutoff-truncated leg) and
    all four components are finite.  Nothing is zero-filled.
    """
    df07_by = {f.stock_id: f for f in df07.facts}
    daily_by = {r.stock_id: r for r in daily.rows}
    basic_by = {r.stock_id: r for r in basic.rows}
    flow_by = {r.stock_id: r for r in moneyflow.rows}
    out: dict[str, StockSupplyFact] = {}
    for stock_id in sorted(set(df07_by) | set(daily_by) | set(basic_by)
                           | set(flow_by)):
        diagnostics: list[Diagnostic] = []
        for leg, present in (("df07", stock_id in df07_by),
                             ("daily", stock_id in daily_by),
                             ("basic", stock_id in basic_by),
                             ("moneyflow", stock_id in flow_by)):
            if not present:
                diagnostics.append(Diagnostic(
                    f"SUPPLY_{leg.upper()}_ROW_MISSING",
                    f"no {leg} row for {stock_id} on {TRADE_DATE}",
                    field=leg, key=(stock_id,)))
        flow = flow_by.get(stock_id)
        large_net = None
        if flow is not None:
            if flow.available_at is None:
                diagnostics.append(Diagnostic(
                    "MONEYFLOW_AVAILABLE_AT_MISSING",
                    "available_at is required for cutoff judgement",
                    field="moneyflow", key=(stock_id,)))
            elif flow.available_at > CUTOFF_AT:
                diagnostics.append(Diagnostic(
                    "MONEYFLOW_POST_CUTOFF",
                    f"available_at={flow.available_at.isoformat()} after cutoff",
                    field="moneyflow", key=(stock_id,)))
            else:
                net = tushare_large_net(flow.buy_elg_yuan, flow.buy_lg_yuan,
                                        flow.sell_elg_yuan, flow.sell_lg_yuan)
                if net.quality == "OK":
                    large_net = net.value
                else:
                    diagnostics.append(Diagnostic(
                        net.reason or "MONEYFLOW_COMPONENT_MISSING_OR_INVALID",
                        "large net not provable from the four components",
                        field="moneyflow", key=(stock_id,)))
        out[stock_id] = StockSupplyFact(
            stock_id=stock_id, df07=df07_by.get(stock_id),
            daily=daily_by.get(stock_id), basic=basic_by.get(stock_id),
            moneyflow=flow, tushare_large_net_yuan=large_net,
            diagnostics=tuple(diagnostics))
    return out


def read_stage5b_stock_supply(
        m01: Any, *, board_code_table: BoardCodeTableBinding | None = None
        ) -> Stage5bStockSupply:
    """DF-07 window plus T-day daily/basic/moneyflow real read ports.

    DF-07 and the calendar share one read-only transaction; the daily,
    basic and moneyflow ports take no connection argument, so they are
    separate SELECT-only reads and the per-source hashes are what binds
    the set for drift detection.  Daily is the exact-tushare default
    (the closed dual source belongs to M03 only).
    """
    df07 = read_stage5b_df07_window(m01, board_code_table=board_code_table)
    daily = m01.read_equity_daily(start_date=TRADE_DATE, end_date=TRADE_DATE,
                                  scope=Scope.all(), purpose=PURPOSE)
    basic = m01.read_equity_basic(start_date=TRADE_DATE, end_date=TRADE_DATE,
                                  scope=Scope.all(), purpose=PURPOSE)
    moneyflow = m01.read_moneyflow(start_date=TRADE_DATE, end_date=TRADE_DATE,
                                   scope=Scope.all(), purpose=PURPOSE)
    hashes = dict(df07.source_hashes)
    for kind, result in (("equity_daily", daily), ("equity_basic", basic),
                         ("moneyflow", moneyflow)):
        hashes[kind] = source_content_hash(kind, result.rows,
                                           quality=result.quality,
                                           diagnostics=result.diagnostics)
    return Stage5bStockSupply(
        trade_date=TRADE_DATE, df07=df07, daily=daily, basic=basic,
        moneyflow=moneyflow,
        facts=merge_stock_supply(df07, daily, basic, moneyflow),
        source_hashes=hashes)


def stock_supply_summary(supply: Stage5bStockSupply) -> dict[str, Any]:
    return {
        "trade_date": supply.trade_date.isoformat(),
        "df07": df07_supply_summary(supply.df07),
        "daily": {"quality": supply.daily.quality,
                  "rows": len(supply.daily.rows),
                  "diagnostic_codes": dict(Counter(
                      d.code for d in supply.daily.diagnostics))},
        "basic": {"quality": supply.basic.quality,
                  "rows": len(supply.basic.rows),
                  "diagnostic_codes": dict(Counter(
                      d.code for d in supply.basic.diagnostics))},
        "moneyflow": {"quality": supply.moneyflow.quality,
                      "rows": len(supply.moneyflow.rows),
                      "diagnostic_codes": dict(Counter(
                          d.code for d in supply.moneyflow.diagnostics))},
        "merged_stocks": len(supply.facts),
        "large_net_provable": sum(
            1 for f in supply.facts.values()
            if f.tushare_large_net_yuan is not None),
        "source_hashes": dict(supply.source_hashes),
        "disclosures": list(supply.disclosures),
    }
