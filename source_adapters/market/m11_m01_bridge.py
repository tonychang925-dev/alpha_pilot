"""Read-only M01-to-M11 projection.

The baseline M01 source does not evidence DF-07 limit regimes, historical board
classification, or complete historical ST coverage.  This bridge deliberately
preserves those gaps; it never derives a limit fact from ``pct_chg`` or a board
from the security code.

M01 ``ReadResult.quality`` real domain (enumerated from every ``ReadResult``
construction in ``m01_postgres.py``): ``OK`` (``_empty`` L312, ``_scoped_result``
L416, raw news L999), ``PARTIAL`` (``_scoped_result`` L414, directory L924, raw
news L999, JYHF raw L1088), ``UNKNOWN`` (``_scoped_result`` L410/L412 and the
explicit UNKNOWN results at L585/L744/L788/L985/L1025/L1027), ``BLOCKED``
(``_blocked`` L304) and ``FAILED`` (``_failed`` L318).  ``AVAILABLE`` and
``SOURCE_RETIRED`` are ``AvailabilityStatus`` values (``core/contracts/m01.py``
L14-20) used for capabilities/indicator availability only; they never appear as
a ``ReadResult.quality``, so they are not mapped here.  Any other quality string
is unrecognized and fails closed as BLOCKED with an explicit diagnostic.

``_scoped_result`` semantics this bridge relies on (``m01_postgres.py``
L404-416): UNKNOWN when nothing was returned or on conflict/extra keys (rows may
still be present -- they are never consumed), PARTIAL when keys are missing or
row/field diagnostics exist (returned rows are typed, with unverified upstream
zeros already nulled at L613-618), otherwise OK.  The M11 atomic statuses
(``core/contracts/m11.py`` L370/L384/L388) admit only
COMPLETE/BLOCKED/UNKNOWN/FAILED, so a batch PARTIAL is resolved per fact, never
passed through as an atomic PARTIAL.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from core.contracts.m01 import Diagnostic, Scope
from core.contracts.m05 import ArtifactStatus
from core.contracts.m11 import (
    CalendarDayView,
    F10_SOURCE_RETIRED_STATUS,
    M01StockAdmissionFactView,
    M01StockBatchReadResult,
    READ_SEMANTICS_PHASE1A,
)

# Only the real M01 ReadResult.quality domain documented above.
_QUALITY_STATUS = {
    "OK": ArtifactStatus.COMPLETE,
    "PARTIAL": ArtifactStatus.PARTIAL,
    "UNKNOWN": ArtifactStatus.UNKNOWN,
    "BLOCKED": ArtifactStatus.BLOCKED,
    "FAILED": ArtifactStatus.FAILED,
}


def _status(quality: str) -> ArtifactStatus:
    """Map a real M01 quality; unrecognized values fail closed as BLOCKED.

    Callers must also attach ``_quality_diagnostics`` so the fail-closed is
    never silent.
    """
    return _QUALITY_STATUS.get(quality, ArtifactStatus.BLOCKED)


def _quality_diagnostics(quality: str, field: str) -> tuple[Diagnostic, ...]:
    if quality in _QUALITY_STATUS:
        return ()
    return (
        Diagnostic(
            code="M11_M01_ECHO_MISMATCH_BLOCKED",
            message=f"Unrecognized M01 quality {quality!r}; projection failed closed.",
            field=field,
        ),
    )


def _row_index(
    rows: tuple, *, requested: tuple[str, ...], trade_date: date, field: str
) -> tuple[dict[str, object], tuple[Diagnostic, ...]]:
    """Index returned rows by stock_id, refusing to mask echo violations.

    Duplicate rows for one stock, rows outside the requested set, and rows
    whose own trade_date differs from the request each produce an explicit
    ``M11_M01_ECHO_MISMATCH_BLOCKED`` diagnostic (Contract: returned
    out-of-request or duplicate stock_id -> BLOCKED); the caller fails the
    whole batch closed when any diagnostic is present.  Nothing is silently
    deduplicated, dropped, or overwritten.
    """
    requested_set = set(requested)
    by_id: dict[str, object] = {}
    diagnostics: list[Diagnostic] = []
    for row in rows:
        if row.stock_id not in requested_set:
            diagnostics.append(Diagnostic(
                code="M11_M01_ECHO_MISMATCH_BLOCKED",
                message=f"M01 returned stock_id {row.stock_id!r} outside the requested set.",
                field=field,
                key=(row.stock_id,),
            ))
            continue
        if row.trade_date != trade_date:
            diagnostics.append(Diagnostic(
                code="M11_M01_ECHO_MISMATCH_BLOCKED",
                message=(
                    f"M01 row for {row.stock_id!r} carries trade_date "
                    f"{row.trade_date!r}, not the requested {trade_date!r}."
                ),
                field=field,
                key=(row.stock_id,),
            ))
            continue
        if row.stock_id in by_id:
            diagnostics.append(Diagnostic(
                code="M11_M01_ECHO_MISMATCH_BLOCKED",
                message=f"M01 returned duplicate rows for stock_id {row.stock_id!r}.",
                field=field,
                key=(row.stock_id,),
            ))
            continue
        by_id[row.stock_id] = row
    return by_id, tuple(diagnostics)


class M11M01Bridge:
    """Project only facts that the frozen baseline M01 adapter can prove."""

    def __init__(self, m01_adapter: object) -> None:
        self._m01 = m01_adapter

    def read_calendar(self, *, exchange: str, trade_date: date, purpose: str) -> CalendarDayView:
        result = self._m01.read_calendar(
            exchange=exchange, start_date=trade_date, end_date=trade_date, purpose=purpose
        )
        status = _status(result.quality)
        diagnostics = [
            *result.diagnostics,
            *_quality_diagnostics(result.quality, "calendar.quality"),
        ]
        rows = result.rows
        # A single returned row echoes its own in-row identity, so an upstream
        # exchange/date mismatch stays visible to the engine guard instead of
        # being overwritten with the request.  With zero or multiple rows
        # there is no unique in-row identity to echo.
        row = rows[0] if len(rows) == 1 else None
        echoed_exchange = row.exchange if row is not None else exchange
        echoed_date = row.trade_date if row is not None else trade_date
        is_open: bool | None = None
        prev_trade_date: date | None = None
        if status is ArtifactStatus.FAILED:
            pass  # FAILED propagates; no row value is consumed.
        elif len(rows) > 1:
            status = ArtifactStatus.BLOCKED
            diagnostics.append(Diagnostic(
                code="M11_CALENDAR_EXCHANGE_BLOCKED",
                message=(
                    f"M01 calendar returned {len(rows)} rows for one "
                    f"({exchange!r}, {trade_date!r}) request; no unique day fact."
                ),
                field="calendar.rows",
            ))
        elif status is ArtifactStatus.BLOCKED:
            pass  # BLOCKED never retains is_open/prev_trade_date from any row.
        elif row is not None and (row.exchange != exchange or row.trade_date != trade_date):
            status = ArtifactStatus.BLOCKED
            diagnostics.append(Diagnostic(
                code="M11_CALENDAR_EXCHANGE_BLOCKED",
                message=(
                    f"M01 calendar row identity ({row.exchange!r}, {row.trade_date!r}) "
                    f"does not echo the request ({exchange!r}, {trade_date!r})."
                ),
                field="calendar.rows",
            ))
        elif status is ArtifactStatus.COMPLETE and row is not None:
            is_open = row.is_open
            prev_trade_date = row.prev_trade_date
        else:
            # UNKNOWN, PARTIAL (not an admitted CalendarDayView status,
            # m11.py L370), or OK with zero rows: the day fact is not proven.
            # Fail closed as UNKNOWN and consume no row value.
            diagnostics.append(Diagnostic(
                code="M11_CALENDAR_UNKNOWN",
                message=(
                    f"M01 calendar quality {result.quality!r} with "
                    f"{len(rows)} row(s) does not prove the requested day."
                ),
                field="calendar.rows",
            ))
            status = ArtifactStatus.UNKNOWN
        return CalendarDayView(
            read_status=status,
            exchange=echoed_exchange,
            trade_date=echoed_date,
            is_open=is_open,
            prev_trade_date=prev_trade_date,
            # Echo the upstream read semantics; never relabel them.
            read_semantics=result.read_semantics,
            diagnostics=tuple(diagnostics),
        )

    def read_stock_admission_facts(
        self, *, trade_date: date, stock_ids: tuple[str, ...], purpose: str
    ) -> M01StockBatchReadResult:
        # The port contract is an explicitly deduplicated ascending request
        # set (m11.py L665).  Duplicates or a non-ascending request are a
        # caller violation: fail closed with a diagnostic instead of silently
        # deduplicating/sorting it away (Scope.ids would also reject
        # duplicates, m01.py L39-40).
        if len(stock_ids) != len(set(stock_ids)) or tuple(sorted(stock_ids)) != tuple(stock_ids):
            return M01StockBatchReadResult(
                read_status=ArtifactStatus.BLOCKED,
                trade_date=trade_date,
                read_semantics=READ_SEMANTICS_PHASE1A,
                market_df07_available=False,
                stock_facts=(),
                diagnostics=(Diagnostic(
                    code="M11_M01_ECHO_MISMATCH_BLOCKED",
                    message=(
                        "stock_ids must be the deduplicated ascending request set; "
                        f"got {tuple(stock_ids)!r}. Request refused, not repaired."
                    ),
                    field="stock_ids",
                ),),
            )
        scope = Scope.ids(*stock_ids) if stock_ids else Scope.empty()
        daily = self._m01.read_equity_daily(
            start_date=trade_date, end_date=trade_date, scope=scope, purpose=purpose
        )
        attrs = self._m01.read_security_attributes(
            trade_date=trade_date, scope=scope, purpose=purpose
        )
        daily_status = _status(daily.quality)
        attr_read_status = _status(attrs.quality)
        daily_by_id, daily_echo = _row_index(
            daily.rows, requested=stock_ids, trade_date=trade_date, field="equity_daily.rows"
        )
        # Attribute rows are echo-validated only; no attribute value is consumed below.
        _attr_by_id, attr_echo = _row_index(
            attrs.rows, requested=stock_ids, trade_date=trade_date,
            field="security_attributes.rows",
        )
        semantics_diagnostics = tuple(
            Diagnostic(
                code="M11_M01_ECHO_MISMATCH_BLOCKED",
                message=f"M01 {name} read_semantics {value!r} is not CURRENT_READ.",
                field=f"{name}.read_semantics",
            )
            for name, value in (
                ("equity_daily", daily.read_semantics),
                ("security_attributes", attrs.read_semantics),
            )
            if value != READ_SEMANTICS_PHASE1A
        )
        batch_diagnostics = (
            *daily.diagnostics,
            *attrs.diagnostics,
            *_quality_diagnostics(daily.quality, "equity_daily.quality"),
            *_quality_diagnostics(attrs.quality, "security_attributes.quality"),
            *daily_echo,
            *attr_echo,
            *semantics_diagnostics,
        )
        failed = ArtifactStatus.FAILED in {daily_status, attr_read_status}
        if daily_echo or attr_echo or semantics_diagnostics:
            # Contract echo guard: out-of-request/duplicate stock_id or a
            # date/semantics mismatch blocks the batch; no facts are projected
            # from a contaminated return.  A concurrent FAILED read outranks
            # BLOCKED and keeps the same diagnostics attached.
            return M01StockBatchReadResult(
                read_status=ArtifactStatus.FAILED if failed else ArtifactStatus.BLOCKED,
                trade_date=trade_date,
                read_semantics=READ_SEMANTICS_PHASE1A,
                market_df07_available=False,
                stock_facts=(),
                diagnostics=batch_diagnostics,
            )
        facts: list[M01StockAdmissionFactView] = []
        for stock_id in stock_ids:
            row = daily_by_id.get(stock_id)
            fact_diagnostics: list[Diagnostic] = []
            close = amount = pre_close = None
            if daily_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
                # OK, or PARTIAL (missing keys / field diagnostics upstream):
                # resolve per stock.  A returned row with a valid close is
                # proven; a missing row or missing close is UNKNOWN.
                if row is None or row.close is None:
                    price_status = ArtifactStatus.UNKNOWN
                    fact_diagnostics.append(Diagnostic(
                        code="M11_M01_ROWS_MISSING_UNKNOWN",
                        message=(
                            f"No proven M01 daily close for {stock_id!r} on "
                            f"{trade_date!r} (batch quality {daily.quality!r})."
                        ),
                        field="equity_daily.rows",
                        key=(stock_id,),
                    ))
                else:
                    try:
                        close_value = Decimal(str(row.close))
                    except InvalidOperation:
                        close_value = None
                    if close_value is None or not close_value.is_finite() or close_value <= 0:
                        # COMPLETE requires a finite close > 0 (m11.py L389);
                        # a contradictory value is refused, never consumed.
                        price_status = ArtifactStatus.BLOCKED
                        fact_diagnostics.append(Diagnostic(
                            code="M11_M01_FACT_CONTRADICTION_BLOCKED",
                            message=f"M01 close {row.close!r} for {stock_id!r} is not finite and > 0.",
                            field="equity_daily.close",
                            key=(stock_id,),
                        ))
                    else:
                        price_status = ArtifactStatus.COMPLETE
                        close = str(row.close)
                        amount = str(row.amount_yuan) if row.amount_yuan is not None else None
                        pre_close = str(row.pre_close) if row.pre_close is not None else None
            else:
                # UNKNOWN / BLOCKED / FAILED (incl. unrecognized quality):
                # keep the upstream status and fill no close/amount/pre_close,
                # even when rows were returned alongside it.
                price_status = daily_status
            # M01 v0.3 does not evidence historical board/ST in this baseline
            # (m01.py L129-130) and the adapter never fills board/is_st/
            # halt_status (m01_postgres.py L859), so a readable name row is
            # still UNKNOWN -- but an upstream BLOCKED stays BLOCKED and
            # FAILED stays FAILED; neither is downgraded to UNKNOWN.
            if attr_read_status in (ArtifactStatus.BLOCKED, ArtifactStatus.FAILED):
                attr_status = attr_read_status
            else:
                attr_status = ArtifactStatus.UNKNOWN
            fact_status = (
                ArtifactStatus.FAILED
                if ArtifactStatus.FAILED in {price_status, attr_status}
                else ArtifactStatus.BLOCKED  # DF-07 is BLOCKED for every stock.
            )
            facts.append(M01StockAdmissionFactView(
                stock_id=stock_id,
                m01_fact_status=fact_status,
                security_attr_status=attr_status,
                board=None,
                is_st=None,
                # No authoritative halt source (m11.py L387); the attribute
                # fact is never COMPLETE here, so no halt value is filled.
                halt_status=None,
                price_daily_status=price_status,
                unadjusted_close_price=close,
                # DF-07 limit/streak evidence is not open in the M01 baseline:
                # honestly BLOCKED, all limit values left None, no pct_chg proxy.
                df07_limit_status=ArtifactStatus.BLOCKED,
                daily_amount_yuan=amount,
                pre_close_price=pre_close,
                f10_source_status=F10_SOURCE_RETIRED_STATUS,
                # Upstream EquityDailyRow/SecurityAttributeRow carry no
                # evidence reference (m01_postgres.py L42-57/L102-115), so
                # both refs stay None; this bridge does not fabricate an
                # authoritative-looking ref from table name + key.
                daily_evidence_ref=None,
                attr_evidence_ref=None,
                diagnostics=tuple(fact_diagnostics),
            ))
        # Batch synthesis (Contract §3.2(2) / §3.3): DF-07 not open is a
        # per-stock df07_limit_status=BLOCKED fact, not a batch BLOCKED --
        # a batch BLOCKED would trip the engine's echo guard
        # (M11_M01_ECHO_MISMATCH_BLOCKED) and discard proven price facts.
        # FAILED stays FAILED; an upstream daily/attrs BLOCKED stays BLOCKED;
        # every other echo-clean batch is PARTIAL (never COMPLETE while the
        # DF-07 / attribute-authority gaps stand, never BLOCKED).
        if failed:
            batch_status = ArtifactStatus.FAILED
        elif ArtifactStatus.BLOCKED in {daily_status, attr_read_status}:
            batch_status = ArtifactStatus.BLOCKED
        else:
            batch_status = ArtifactStatus.PARTIAL
        return M01StockBatchReadResult(
            read_status=batch_status,
            trade_date=trade_date,
            read_semantics=READ_SEMANTICS_PHASE1A,
            market_df07_available=False,
            stock_facts=tuple(facts),
            diagnostics=(
                *batch_diagnostics,
                Diagnostic(
                    code="M11_M01_DF07_BLOCKED",
                    message=(
                        "M01 baseline does not open DF-07 real limit/streak "
                        "evidence; df07_limit_status is BLOCKED for every stock."
                    ),
                    field="df07",
                ),
            ),
        )
