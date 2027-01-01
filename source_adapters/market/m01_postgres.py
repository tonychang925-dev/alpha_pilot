"""Unified SELECT-only PostgreSQL adapter for M01 Contract v0.3.

The adapter deliberately does not depend on ATA's gateway/factory.  Every
connection is forced read-only, every transaction is rolled back, and only
static SELECT statements with bound values are accepted.
"""

from __future__ import annotations

import hashlib
import re
from bisect import bisect_left, bisect_right
from contextlib import contextmanager
from dataclasses import dataclass
from dataclasses import asdict
from datetime import date, datetime, time, timedelta, timezone
import json
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Any, Callable, Iterable, Mapping, Sequence

from core.contracts.m01 import (
    RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
    AvailabilityStatus,
    Df07LimitFactRow,
    Df07LimitFactsSnapshot,
    Diagnostic,
    HotspotBatchCredential,
    JiuyanCommittedBatchHeader,
    OfficialL1CatalogRow,
    OfficialL1CatalogSnapshot,
    ProviderCapability,
    ReadResult,
    Scope,
    ScopeKind,
    SnapshotContentIdentity,
    TaxonomyEdgeRow,
    TaxonomyEdgesSnapshot,
    ThsHotReasonRow,
    ThsHotReasonSnapshot,
)
from engines.market_state_engine.m01_facts import (
    DF07_CALENDAR_BASIS,
    DF07_SOURCE_ORDER,
    Board,
    classify_board,
    df07_is_new_listing,
    df07_lu_status,
    df07_resolve_st,
)
from core.contracts.m05 import ArtifactStatus, HotspotBatchReadResult, RawHotspotRecord
from core.contracts.u01_snapshot_contract import SNAPSHOT_HASH_SPECS, hash_row_stream


# SQL transplanted verbatim from ai_theme_app main
# 77f34fe042ec615d9f2fa387e2aaf58c5be73065,
# database_service/managers/postgres_manager.py U01_OFFICIAL_L1_CATALOG_SQL
# (L238-250), U01_TAXONOMY_EDGES_SQL (L358-367) and
# U01_DATABASE_IDENTITY_SQL (L132-136).  Single mechanical adaptation:
# asyncpg $1 -> psycopg2 %s placeholder.
U01_OFFICIAL_L1_CATALOG_SQL = """
SELECT subject_key::text AS subject_key,
       subject_name::text AS subject_name,
       parent_subject_key::text AS parent_subject_key,
       node_level,
       source_type::text AS source_type,
       ingest_batch_id::text AS ingest_batch_id
FROM subject_node_staging
WHERE ingest_batch_id = %s
  AND source_type = 'jyhf_full_theme_list'
  AND node_level = 1
ORDER BY subject_key ASC NULLS FIRST
"""

U01_TAXONOMY_EDGES_SQL = """
SELECT id,
       parent_subject_key::text AS parent_subject_key,
       child_subject_key::text AS child_subject_key,
       relation_type::text AS relation_type,
       source_file::text AS source_file
FROM jyhf_subject_taxonomy_relation
ORDER BY parent_subject_key ASC NULLS FIRST,
         child_subject_key ASC NULLS FIRST,
         relation_type ASC NULLS FIRST
"""

U01_DATABASE_IDENTITY_SQL = """
SELECT host(inet_server_addr()) AS host,
       inet_server_port() AS port,
       current_database() AS database_name
"""


ConnectionFactory = Callable[[], Any]
_EQUITY_ID = re.compile(r"^[0-9]{6}\.(?:SZ|SH|BJ)$")
# Stage-5a M03 only (Mira #15 7695241765): the closed two-value daily
# source set, entered solely through read_equity_daily's explicit
# ``daily_sources`` parameter.  Default (no parameter) stays exact
# ``tushare`` for M01/M02/DF-07 and stage 1-4 callers, hash and behaviour
# unchanged.  No other source_name is ever read through this path.
STAGE5A_M03_DAILY_SOURCES = ("tushare", "tushare_local_backfill")
STAGE5A_M03_DAILY_SOURCE_IDENTITY = "stock_daily_snapshot:tushare+tushare_local_backfill"
# Measured 2026-12-14, 5432 read-only, window 2025-09-29..2026-12-03:
# backfill 51,245 rows / 13 dates; the ten open days below plus one row
# each on 2026-03-27/03-30/03-31.  Same-stock same-day overlap with
# tushare is 0 (complementary partition, not a dual-source conflict);
# both sources for the ten days were written in one batch on
# 2026-04-17 20:35-20:36 +08:00; backfill close/volume/pre_close are
# fully populated and the price chain is continuous (000001.SZ
# 2026-03-31 close 11.0800 = 04-01 backfill pre_close; 04-15 backfill
# close 11.2100 = 04-16 tushare pre_close).  Disclosure only, never a
# criterion or a pass threshold.
STAGE5A_M03_BACKFILL_LIMITATION = (
    "DAILY_SOURCE=stock_daily_snapshot:tushare+tushare_local_backfill;"
    "BACKFILL_TEN_OPEN_DAYS=2026-04-01:5120,2026-04-02:5120,2026-04-03:5121,"
    "2026-04-07:5120,2026-04-08:5124,2026-04-09:5126,2026-04-10:5127,"
    "2026-04-13:5128,2026-04-14:5130,2026-04-15:5126;"
    "BACKFILL_ALSO_2026-03-27:1,2026-03-30:1,2026-03-31:1;"
    "COMPLEMENTARY_PARTITION_SAME_STOCK_SAME_DAY_OVERLAP_0;"
    "SAME_BATCH_2026-04-17T20:35+08:00;"
    "OVERLAP_IF_ANY_DUPLICATE_KEY_FAIL_CLOSED_NO_PRIORITY"
)
_INDEX_ID = re.compile(r"^[^:]+:[^:]+$")


@dataclass(frozen=True)
class CalendarRow:
    exchange: str
    trade_date: date
    is_open: bool
    prev_trade_date: date | None
    next_trade_date: date | None
    loaded_at: datetime | None
    source: str = "trade_calendar"


@dataclass(frozen=True)
class EquityDailyRow:
    stock_id: str
    trade_date: date
    name: str | None
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None
    pre_close: Decimal | None
    pct_chg: Decimal | None
    volume_shou: Decimal | None
    amount_yuan: Decimal | None
    source: str
    created_at: datetime | None
    updated_at: datetime | None


@dataclass(frozen=True)
class IndexDailyRow:
    index_id: str
    market: str
    index_code: str
    trade_date: date
    name: str | None
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None
    pre_close: Decimal | None
    pct_chg: Decimal | None
    volume_raw: Decimal | None
    amount_yuan: Decimal | None
    source: str
    created_at: datetime | None
    updated_at: datetime | None


INDEX_PRICE_QUANTUM = Decimal("0.001")


def normalize_index_price(value: Decimal | None) -> Decimal | None:
    """Recover an akshare index OHLC price at its 3-decimal source precision.

    Evidence (measured 2026-12-13, 5432 ``index_daily_kline``, SELECT-only):
    open/high/low/close are unconstrained ``numeric`` (no precision/scale),
    and all 929 akshare rows x 4 OHLC fields are the exact Decimal expansion
    of a float64 (``Decimal(float(v)) == v``) whose shortest float64
    representation has at most 3 decimals -- e.g. SSE 2026-12-03 close
    3664.02100000000018553691916167736053466796875 is float64 3664.021
    written through an unconstrained numeric column.  The residual is
    representation only; the source precision is 3 decimals.

    Contract basis: M02 Contract v0.1 L683 (T-M02-01, SHA-256
    a88a33d144915219efad226dcb76f230070b3238406cb3dda50408f4ea264d26)
    compares SSE 1:000001 OHLC after ``quantize("0.001")``; that line
    writes no rounding parameter, so the rounding detail here is not
    claimed as contract-frozen.  This code passes ROUND_HALF_EVEN (the
    Decimal default context rounding) explicitly, and the exact-equality
    check below makes the mode immaterial for every accepted value: an
    accepted value is never actually rounded.

    No epsilon and no tolerance: a float64 expansion is recovered exactly
    via its shortest representation, any other Decimal is taken as-is, and
    the result must then be *exactly* representable at 3 decimals.  A value
    carrying real sub-0.001 information (e.g. 3664.0215, plain or as its
    float64 expansion) raises ``ValueError`` instead of being rounded, so
    this never masks a source-precision change.  ``None`` passes through.
    """
    if value is None:
        return None
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"index price must be a finite Decimal: {value!r}")
    try:
        as_float = float(value)
    except OverflowError as exc:
        raise ValueError(f"index price out of float64 range: {value!r}") from exc
    recovered = Decimal(str(as_float)) if Decimal(as_float) == value else value
    try:
        normalized = recovered.quantize(INDEX_PRICE_QUANTUM, rounding=ROUND_HALF_EVEN)
    except InvalidOperation as exc:
        raise ValueError(f"index price not representable at 3 decimals: {value!r}") from exc
    if normalized != recovered:
        raise ValueError(
            f"index price carries sub-0.001 information, refusing to round: {value!r}")
    return normalized


@dataclass(frozen=True)
class EquityBasicRow:
    stock_id: str
    trade_date: date
    turnover_rate_pct: Decimal | None
    turnover_rate_f_pct: Decimal | None
    volume_ratio: Decimal | None
    float_share_raw: Decimal | None
    source: str
    created_at: datetime | None
    updated_at: datetime | None


@dataclass(frozen=True)
class AdjustmentFactorRow:
    stock_id: str
    trade_date: date
    factor: Decimal
    source: str = "stock_adj_factor_daily"
    known_at: datetime | None = None


@dataclass(frozen=True)
class SecurityAttributeRow:
    stock_id: str
    trade_date: date
    list_date: date | None
    delist_date: date | None
    list_status: str | None
    name: str | None
    name_source: str | None
    name_effective_from: date | None
    loaded_at: datetime | None
    board: str | None = None
    is_st: bool | None = None
    halt_status: str | None = None


@dataclass(frozen=True)
class ThemeMemberRow:
    subject_source_id: str
    stock_source_id: str
    member_date: date
    name: str | None
    subject_name: str | None
    source_batch: str | None
    created_at: datetime | None
    updated_at: datetime | None


@dataclass(frozen=True)
class ThemeDirectoryRow:
    raw_subject_id: str
    name: str
    level: int
    parent_source_id: str | None
    ancestors_raw: str | None
    source: str
    source_version: str | None
    source_batch: str | None


@dataclass(frozen=True)
class MoneyflowRow:
    stock_id: str
    trade_date: date
    buy_elg_yuan: Decimal | None
    buy_lg_yuan: Decimal | None
    sell_elg_yuan: Decimal | None
    sell_lg_yuan: Decimal | None
    available_at: datetime | None
    collected_at: datetime | None
    created_at: datetime | None
    source: str
    source_endpoint: str
    source_version: str | None
    semantic_type: str
    source_quality: str
    not_owner_identity: bool | None


@dataclass(frozen=True)
class RawNewsRow:
    source_event_id: str
    title: str | None
    content: str | None
    source: str
    publish_date: date | None
    publish_time_raw: time | None
    url: str | None
    created_at: datetime | None
    updated_at: datetime | None
    known_at: datetime | None = None


@dataclass(frozen=True)
class JiuyanGroup:
    group_index: int
    action_field_id: str | None
    field_name: str | None
    reported_count: int | None
    reason: str | None
    raw_group: Any


@dataclass(frozen=True)
class JiuyanMember:
    group_index: int
    member_index: int
    source_stock_code: str | None
    stock_code: str | None
    exchange_prefix: str | None
    stock_name: str | None
    expound: str | None
    raw_item: Any


@dataclass(frozen=True)
class JiuyanBatchRow:
    batch_id: str
    trade_date: date
    source_file: str
    source_sha256: str
    imported_at: datetime
    declared_group_count: int
    declared_member_count: int
    status: str
    groups: tuple[JiuyanGroup, ...]
    members: tuple[JiuyanMember, ...]


@dataclass(frozen=True)
class JyhfRawCaptureRow:
    capture_id: int
    captured_at: datetime
    endpoint_key: str
    endpoint: str
    request_params: Any
    response_hash: str
    raw_payload: Any
    parse_status: str | None


@dataclass(frozen=True)
class BoardCodeTableEntry:
    """One explicit approved code-table row supplied to the DF-07 read port.

    ``board`` is the caller's contract literal (``MAIN`` / ``STAR_688``);
    the adapter maps only those two closed values and never guesses.
    """
    exchange: str
    suffix: str
    prefix3: str
    board: str
    effective_from: date
    effective_to: date | None


@dataclass(frozen=True)
class BoardCodeTableBinding:
    """Explicit code table plus its versioned content-hash reference."""
    ref: str
    rows: tuple[BoardCodeTableEntry, ...]


@dataclass(frozen=True)
class Df07HighRow:
    """T-day raw high from exactly the DF-07 price-row selection."""
    stock_id: str
    close: Decimal | None
    high: Decimal | None
    source_name: str


def _board_from_code_table(stock_id: str, trade_date: date,
                           table: BoardCodeTableBinding) -> Board | None:
    boards = {"MAIN": Board.MAIN, "STAR_688": Board.STAR}
    for row in table.rows:
        if (row.exchange, row.suffix, row.prefix3) == ("SSE", ".SH", stock_id[:3]) \
                and stock_id[6:] == ".SH" \
                and row.effective_from <= trade_date \
                and (row.effective_to is None or trade_date <= row.effective_to):
            return boards.get(row.board)
    return None

def _df07_listing_open_days(list_date: date | None, calendar_start: date | None,
                            trade_date: date,
                            open_days: Sequence[date]) -> int | None:
    """Python equivalent of the former correlated listing_open_days count.

    ``open_days`` is the sorted SSE is_open=1 dates.  None list_date stays
    None; the window is [max(list_date, calendar_start), trade_date]
    inclusive (SQL greatest/BETWEEN, greatest ignoring a NULL
    calendar_start), and a start after trade_date counts 0.
    """
    if list_date is None:
        return None
    start = list_date if calendar_start is None else max(list_date, calendar_start)
    if start > trade_date:
        return 0
    return bisect_right(open_days, trade_date) - bisect_left(open_days, start)


def _df07_merge_jyhf(rows: list[dict[str, Any]],
                     jyhf_rows: Sequence[dict[str, Any]]) -> Any | None:
    """Merge standalone jyhf rows into fact rows by code6 (LEFT JOIN shape).

    Absent code6 gets None names/as_of/ingested_at.  A duplicate jyhf
    code6 returns that code6 without merging anything, so the caller can
    fail closed; the first row is never silently taken.  Name sets are
    carried exactly as read.
    """
    by_code: dict[Any, dict[str, Any]] = {}
    for jyhf in jyhf_rows:
        if jyhf["code6"] in by_code:
            return jyhf["code6"]
        by_code[jyhf["code6"]] = jyhf
    for row in rows:
        jyhf = by_code.get(row["code6"])
        row["jyhf_names"] = jyhf["names"] if jyhf is not None else None
        row["jyhf_as_of"] = jyhf["as_of"] if jyhf is not None else None
        row["jyhf_ingested_at"] = jyhf["ingested_at"] if jyhf is not None else None
    return None


def psycopg2_connection_factory(dsn: str) -> ConnectionFactory:
    """Build a factory without importing psycopg2 until a real read occurs."""

    def connect() -> Any:
        import psycopg2  # type: ignore[import-not-found]

        return psycopg2.connect(
            dsn,
            options="-c default_transaction_read_only=on "
            "-c statement_timeout=5000 -c lock_timeout=1000",
        )

    return connect



def _stage2_canonical(value: Any) -> Any:
    """One scalar canon for DF-07/THS content hashes (no read_at anywhere)."""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat() if value.tzinfo else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (tuple, list)):
        return [_stage2_canonical(v) for v in value]
    if isinstance(value, dict):
        return {k: _stage2_canonical(v) for k, v in sorted(value.items())}
    return value


def _stage2_content_hash(kind: str, trade_date: date, rows: Sequence[dict[str, Any]],
                         *, board_code_table_ref: str | None = None) -> str:
    payload = {"kind": kind, "trade_date": trade_date.isoformat(),
               "rows": [_stage2_canonical(r) for r in rows]}
    if board_code_table_ref is not None:
        # Explicit stage-5a table only; the default preimage (and therefore
        # every stage-2 hash) is byte-identical when no table is supplied.
        payload["board_code_table_ref"] = board_code_table_ref
    return hashlib.sha256(json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode("utf-8")).hexdigest()


class PostgresM01Adapter:
    def __init__(
        self,
        connection_factory: ConnectionFactory,
        *,
        allowed_all_purposes: Iterable[str] = (),
    ) -> None:
        self._connection_factory = connection_factory
        self._allowed_all_purposes = frozenset(allowed_all_purposes)

    @staticmethod
    def capabilities() -> tuple[ProviderCapability, ...]:
        """DF-01 capability declaration; table existence is not availability."""

        available = AvailabilityStatus.AVAILABLE
        return (
            ProviderCapability("read_calendar", "trade_calendar:SSE", ("is_open", "prev_trade_date", "next_trade_date"), (), available, "Contract-v0.3 §1.1"),
            ProviderCapability("read_equity_daily", "stock_daily_snapshot:tushare", ("open", "high", "low", "close", "pre_close", "pct_chg", "volume_shou", "amount_yuan"), (("price", "CNY/share"), ("volume_shou", "shou"), ("amount_yuan", "CNY")), available, "ATA 77f34fe + Contract-v0.3 §1.1"),
            ProviderCapability("read_index_daily", "index_daily_kline:akshare", ("open", "high", "low", "close", "volume_raw"), (("ohlc", "index-point"), ("volume_raw", "UNKNOWN")), available, "Contract-v0.3 §1.1"),
            ProviderCapability("read_equity_basic", "stock_daily_basic_snapshot:tushare.daily_basic", ("turnover_rate_pct", "turnover_rate_f_pct", "volume_ratio"), (("turnover", "percent"),), available, "Contract-v0.3 §1.1"),
            ProviderCapability("read_adjustment_factor", "stock_adj_factor_daily:tushare", ("factor",), (("factor", "dimensionless"),), available, "ATA daily-bar job @77f34fe"),
            ProviderCapability("read_security_attributes", "stock_listing+stock_name_change", ("list_date", "name"), (), available, "Contract-v0.3 §1.1"),
            ProviderCapability("read_theme_members", "subject_stock_daily_snapshot", ("subject_source_id", "stock_source_id", "source_batch"), (), available, "Contract-v0.3 §1.1"),
            ProviderCapability("read_theme_directory", "jyhf_subject_node_staging", ("raw_subject_id", "name", "level", "parent_source_id"), (), available, "Contract-v0.3 §1.1; L2/L3 node identity only (integration v0.1 §5.1 erratum)"),
            ProviderCapability("read_moneyflow", "stock_fund_flow_daily:tushare/moneyflow/order_size_flow", ("buy_elg_yuan", "buy_lg_yuan", "sell_elg_yuan", "sell_lg_yuan"), (("amounts", "CNY-already-converted"),), available, "ATA collection_task_runners @77f34fe"),
            ProviderCapability("read_raw_news", "news_raw", ("title", "content", "publish_date", "publish_time_raw"), (("publish_time", "TZ_UNVERIFIED"),), available, "Contract-v0.3 §1.1"),
            ProviderCapability("read_jiuyan_batch", "jiuyan_attribution_raw", ("groups", "members", "source_sha256"), (), available, "Contract-v0.3 §1.1"),
            ProviderCapability("read_official_l1_catalog", "subject_node_staging:jyhf_full_theme_list", ("subject_key", "subject_name", "node_level"), (), available, "integration v0.1 §5.1; explicit verified batch, signed hash gate"),
            ProviderCapability("read_taxonomy_edges", "jyhf_subject_taxonomy_relation", ("parent_subject_key", "child_subject_key", "relation_type"), (), available, "integration v0.1 §5.1-5.2; RUN_BOUND content-addressed snapshot"),
            ProviderCapability("read_official_hotspots", "subject_rank_daily:snapshot_agg", ("subject_key", "heat"), (), available, "integration v0.1 §3/§4; single-source build-run credential gate"),
            ProviderCapability("discover_jiuyan_committed_batch", "jiuyan_attribution_import_batch", ("batch_id", "source_sha256", "group_count", "member_count"), (), available, "stage-2 13-item ruling item 7; header identity/counts/SHA only, 0 batches UNKNOWN, many BLOCKED, never latest/MAX"),
            ProviderCapability("read_df07_limit_facts", "stock_daily_snapshot+stock_listing+stock_name_change+trade_calendar", ("status", "is_st", "board", "has_bar"), (), available, "stage-2 DF-07 (mf SQL_FACT_INPUTS transcribed); main-board identity, halt, streak and big-bull remain unproven/BLOCKED; SSE calendar basis disclosed"),
            ProviderCapability("read_ths_hot_reasons", "ths_hot_reason_snapshot", ("code6", "reason_raw", "reason_tags"), (), available, "stage-2 13-item ruling item 12; mf SQL_ATTR_THS caliber, bare 6-digit codes only"),
            ProviderCapability("read_jyhf_raw", "jyhf_market_raw_capture", ("endpoint_key", "response_hash", "raw_payload"), (), available, "raw capture only; official hotspots via read_official_hotspots"),
        )

    @staticmethod
    def _validate_window(start_date: date, end_date: date) -> Diagnostic | None:
        if start_date > end_date:
            return Diagnostic("INVALID_DATE_WINDOW", "start_date is after end_date")
        return None

    def _validate_request(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
        identifier_pattern: re.Pattern[str] | None = None,
    ) -> Diagnostic | None:
        invalid_window = self._validate_window(start_date, end_date)
        if invalid_window:
            return invalid_window
        if not purpose.strip():
            return Diagnostic("PURPOSE_REQUIRED", "a non-empty purpose is required")
        if purpose not in self._allowed_all_purposes:
            return Diagnostic(
                "BLOCKED_SOURCE_PERMISSION",
                "source access is not authorized for this purpose",
            )
        if identifier_pattern is not None and scope.kind is ScopeKind.IDS:
            invalid = tuple(i for i in scope.identifiers if not identifier_pattern.fullmatch(i))
            if invalid:
                code = "INVALID_SECURITY_ID" if identifier_pattern is _EQUITY_ID else "INVALID_INDEX_ID"
                return Diagnostic(code, f"invalid fully-qualified identifiers: {invalid!r}")
        return None

    @staticmethod
    def _blocked(source: str, scope: Scope, diagnostic: Diagnostic) -> ReadResult[Any]:
        return ReadResult(
            (),
            AvailabilityStatus.BLOCKED.value,
            source,
            scope,
            diagnostics=(diagnostic,),
        )

    @staticmethod
    def _empty(source: str, scope: Scope) -> ReadResult[Any]:
        return ReadResult((), "OK", source, scope)

    @staticmethod
    def _failed(source: str, scope: Scope, error: Exception) -> ReadResult[Any]:
        return ReadResult(
            (),
            AvailabilityStatus.FAILED.value,
            source,
            scope,
            diagnostics=(
                Diagnostic(
                    "FAILED_SOURCE",
                    f"source read failed: {type(error).__name__}",
                ),
            ),
        )

    @staticmethod
    def _requested_keys(scope: Scope, start_date: date, end_date: date) -> tuple[str, ...]:
        if scope.kind is not ScopeKind.IDS:
            return ()
        day_count = (end_date - start_date).days + 1
        return tuple(
            f"{identifier}@{start_date + timedelta(days=offset)}"
            for identifier in scope.identifiers
            for offset in range(day_count)
        )

    @staticmethod
    def _requested_keys_for_dates(
        scope: Scope, trading_dates: Sequence[date]
    ) -> tuple[str, ...]:
        if scope.kind is not ScopeKind.IDS:
            return ()
        return tuple(
            f"{identifier}@{trade_date}"
            for identifier in scope.identifiers
            for trade_date in trading_dates
        )

    def _sse_trading_dates(
        self, start_date: date, end_date: date
    ) -> tuple[tuple[date, ...], Diagnostic | None]:
        rows = self._query(
            """SELECT cal_date, is_open
               FROM trade_calendar
               WHERE exchange = 'SSE' AND cal_date BETWEEN %s AND %s
               ORDER BY cal_date""",
            (start_date, end_date),
        )
        expected_calendar_dates = {
            start_date + timedelta(days=offset)
            for offset in range((end_date - start_date).days + 1)
        }
        returned_calendar_dates = {row["cal_date"] for row in rows}
        if returned_calendar_dates != expected_calendar_dates:
            return (), Diagnostic(
                "UNKNOWN_TRADING_CALENDAR",
                "SSE trading calendar does not cover the complete requested window",
            )
        if any(row["is_open"] not in (0, 1) for row in rows):
            return (), Diagnostic(
                "UNKNOWN_TRADING_CALENDAR",
                "SSE trading calendar contains an invalid open state",
            )
        return tuple(row["cal_date"] for row in rows if row["is_open"] == 1), None

    @staticmethod
    def _scoped_result(
        *,
        rows: Sequence[Any],
        source: str,
        scope: Scope,
        requested_keys: Sequence[str],
        returned_keys: Sequence[str],
        diagnostics: Sequence[Diagnostic] = (),
    ) -> ReadResult[Any]:
        requested = tuple(dict.fromkeys(requested_keys))
        returned = tuple(dict.fromkeys(returned_keys))
        requested_set = set(requested)
        returned_set = set(returned)
        missing = sorted(requested_set - returned_set)
        extra = sorted(returned_set - requested_set) if requested else []
        completed_diagnostics = list(diagnostics)
        completed_diagnostics.extend(
            Diagnostic("MISSING_REQUESTED_KEY", "requested key was not returned", key=(key,))
            for key in missing
        )
        completed_diagnostics.extend(
            Diagnostic("EXTRA_RETURNED_KEY", "returned key is outside the requested scope", key=(key,))
            for key in extra
        )
        conflict = any(item.code.startswith("CONFLICT_") for item in completed_diagnostics)
        if not returned and (requested or scope.kind is ScopeKind.ALL):
            if not requested:
                completed_diagnostics.append(
                    Diagnostic("MISSING_SCOPE_DATA", "non-empty scope returned no data")
                )
            quality = AvailabilityStatus.UNKNOWN.value
        elif conflict or extra:
            quality = AvailabilityStatus.UNKNOWN.value
        elif missing or completed_diagnostics:
            quality = AvailabilityStatus.PARTIAL.value
        else:
            quality = "OK"
        return ReadResult(
            tuple(rows),
            quality,
            source,
            scope,
            requested,
            returned,
            tuple(completed_diagnostics),
        )

    @staticmethod
    def _blocked_index_b_fields(
        row: Mapping[str, Any],
    ) -> tuple[None, None, None, tuple[Diagnostic, ...]]:
        key = (row["market"], row["index_code"], row["trade_date"])
        diagnostics = tuple(
            Diagnostic(
                "BLOCKED_INDEX_B_FIELD_EVIDENCE",
                "index B-class field is unavailable without contract evidence",
                field,
                key,
            )
            for field in ("pre_close", "pct_chg", "amount")
        )
        return None, None, None, diagnostics

    @contextmanager
    def read_only_transaction(self):
        """One REPEATABLE READ READ ONLY connection for several read-port calls.

        Callers pass the yielded connection back into read methods; it is
        rolled back and closed here, never by the individual reads.
        """
        from psycopg2.extensions import ISOLATION_LEVEL_REPEATABLE_READ
        connection = self._connection_factory()
        try:
            connection.set_session(
                isolation_level=ISOLATION_LEVEL_REPEATABLE_READ,
                readonly=True, autocommit=False)
            yield connection
        finally:
            connection.rollback()
            connection.close()

    def _query(self, sql: str, params: Sequence[Any],
               connection: Any | None = None) -> list[dict[str, Any]]:
        normalized = sql.lstrip().upper()
        if not (normalized.startswith("SELECT") or normalized.startswith("WITH")):
            raise RuntimeError("M01 adapter rejected non-SELECT SQL")
        own_connection = connection is None
        if own_connection:
            connection = self._connection_factory()
        cursor = None
        try:
            if own_connection:
                connection.set_session(readonly=True, autocommit=False)
            cursor = connection.cursor()
            cursor.execute(sql, tuple(params))
            raw_rows = cursor.fetchall()
            if not raw_rows:
                return []
            if isinstance(raw_rows[0], Mapping):
                return [dict(row) for row in raw_rows]
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row)) for row in raw_rows]
        finally:
            if cursor is not None:
                cursor.close()
            if own_connection:
                connection.rollback()
                connection.close()

    @staticmethod
    def _scope_sql(scope: Scope, column: str) -> tuple[str, list[Any]]:
        if scope.kind is ScopeKind.ALL:
            return "", []
        if scope.kind is ScopeKind.IDS:
            return f" AND {column} = ANY(%s)", [list(scope.identifiers)]
        raise AssertionError("EMPTY scope must return before SQL construction")

    @staticmethod
    def _unique_rows(
        rows: Sequence[dict[str, Any]], key_fields: Sequence[str]
    ) -> tuple[list[dict[str, Any]], tuple[Diagnostic, ...]]:
        grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
        for row in rows:
            key = tuple(row[field] for field in key_fields)
            grouped.setdefault(key, []).append(row)
        diagnostics = tuple(
            Diagnostic(
                "CONFLICT_DUPLICATE_KEY",
                "multiple rows compete for one business key",
                key=key,
            )
            for key, values in grouped.items()
            if len(values) != 1
        )
        unique = [values[0] for values in grouped.values() if len(values) == 1]
        return unique, diagnostics

    def read_calendar(
        self,
        *,
        exchange: str,
        start_date: date,
        end_date: date,
        purpose: str,
        connection: Any | None = None,
    ) -> ReadResult[CalendarRow]:
        scope = Scope.ids(exchange)
        invalid = self._validate_request(
            start_date=start_date,
            end_date=end_date,
            scope=scope,
            purpose=purpose,
        )
        if invalid:
            return self._blocked("trade_calendar", scope, invalid)
        if exchange != "SSE":
            return self._blocked(
                "trade_calendar",
                scope,
                Diagnostic("BLOCKED_SOURCE_PERMISSION", "only SSE calendar is evidenced"),
            )
        try:
            rows = self._query(
                """
                SELECT c.exchange, c.cal_date, c.is_open, c.pretrade_date, c.loaded_at,
                       (SELECT max(p.cal_date) FROM trade_calendar p
                         WHERE p.exchange = c.exchange AND p.is_open = 1 AND p.cal_date < c.cal_date) AS prev_open,
                       (SELECT min(n.cal_date) FROM trade_calendar n
                         WHERE n.exchange = c.exchange AND n.is_open = 1 AND n.cal_date > c.cal_date) AS next_open
                FROM trade_calendar c
                WHERE c.exchange = %s AND c.cal_date BETWEEN %s AND %s
                ORDER BY c.cal_date
                """,
                (exchange, start_date, end_date),
                connection=connection,
            )
        except Exception as error:
            return self._failed("trade_calendar", scope, error)
        diagnostics: list[Diagnostic] = []
        typed: list[CalendarRow] = []
        for row in rows:
            if row["is_open"] not in (0, 1):
                diagnostics.append(Diagnostic("INVALID_CALENDAR_STATE", "is_open is not boolean-like", key=(exchange, row["cal_date"])))
                continue
            if row["prev_open"] != row["pretrade_date"]:
                diagnostics.append(Diagnostic("CONFLICT_PREVIOUS_OPEN", "pretrade_date disagrees with calendar", key=(exchange, row["cal_date"])))
                continue
            typed.append(
                CalendarRow(
                    exchange,
                    row["cal_date"],
                    row["is_open"] == 1,
                    row["pretrade_date"],
                    row["next_open"],
                    row["loaded_at"],
                )
            )
        return self._scoped_result(
            rows=typed,
            source="trade_calendar",
            scope=scope,
            requested_keys=self._requested_keys(scope, start_date, end_date),
            returned_keys=(f"{row.exchange}@{row.trade_date}" for row in typed),
            diagnostics=diagnostics,
        )

    @classmethod
    def _equity_daily_unique_rows(cls, rows, *, dual_source: bool):
        """Default key keeps source_name (exact-tushare behaviour unchanged).

        Stage-5a dual source keys on (trade_date, stock_id) alone, so a
        same-stock same-day overlap across sources -- or a duplicate
        within one source -- yields CONFLICT_DUPLICATE_KEY and no row:
        no priority, neither row is taken (Mira 7695241765 item 2).
        """
        if dual_source:
            return cls._unique_rows(rows, ("trade_date", "stock_id"))
        return cls._unique_rows(rows, ("trade_date", "stock_id", "source_name"))

    def read_equity_daily(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
        strict_pit: bool = False,
        daily_sources: tuple[str, ...] | None = None,
    ) -> ReadResult[EquityDailyRow]:
        # daily_sources=None is the frozen default: exact tushare, same
        # SQL, source identity, keys and hashes as before stage 5a.  The
        # only other accepted value is the closed stage-5a M03 pair.
        dual_source = daily_sources is not None
        source = (STAGE5A_M03_DAILY_SOURCE_IDENTITY if dual_source
                  else "stock_daily_snapshot:tushare")
        if dual_source and tuple(daily_sources) != STAGE5A_M03_DAILY_SOURCES:
            return self._blocked(
                source, scope,
                Diagnostic("BLOCKED_SOURCE_PERMISSION",
                           "daily_sources must be exactly "
                           "('tushare', 'tushare_local_backfill')"))
        invalid = self._validate_request(
            start_date=start_date,
            end_date=end_date,
            scope=scope,
            purpose=purpose,
            identifier_pattern=_EQUITY_ID,
        )
        if invalid:
            return self._blocked(source, scope, invalid)
        if scope.kind is ScopeKind.EMPTY:
            return self._empty(source, scope)
        if strict_pit:
            return ReadResult(
                (),
                AvailabilityStatus.UNKNOWN.value,
                source,
                scope,
                diagnostics=(Diagnostic("UNKNOWN_KNOWN_AT", "current rows cannot reconstruct historical versions"),),
                read_semantics="PIT_REJECTED",
            )
        clause, scope_params = self._scope_sql(scope, "stock_id")
        try:
            rows = self._query(
                """
                SELECT trade_date, stock_id, stock_name, open_price, high_price,
                       low_price, close_price, pre_close, pct_chg, volume, amount,
                       source_name, created_at, updated_at
                FROM stock_daily_snapshot
                WHERE trade_date BETWEEN %s AND %s
                  AND """ + ("source_name IN ('tushare', 'tushare_local_backfill')"
                              if dual_source else "source_name = 'tushare'") + """
                """ + clause + " ORDER BY trade_date, stock_id, updated_at NULLS LAST",
                (start_date, end_date, *scope_params),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        unique, conflicts = self._equity_daily_unique_rows(
            rows, dual_source=dual_source)
        diagnostics = list(conflicts)
        typed: list[EquityDailyRow] = []
        for row in unique:
            name = row["stock_name"] or None
            if name is None:
                diagnostics.append(Diagnostic("UNKNOWN_NAME", "source stock_name is empty", "name", (row["stock_id"], row["trade_date"])))
            def equity_value(field: str) -> Decimal | None:
                value = row[field]
                if value == 0:
                    diagnostics.append(Diagnostic("UNVERIFIED_UPSTREAM_ZERO", "source write path can default missing values to zero", field, (row["stock_id"], row["trade_date"])))
                    return None
                return value

            raw_amount = equity_value("amount")
            amount = raw_amount * Decimal("1000") if raw_amount is not None else None
            typed.append(
                EquityDailyRow(
                    row["stock_id"],
                    row["trade_date"],
                    name,
                    equity_value("open_price"),
                    equity_value("high_price"),
                    equity_value("low_price"),
                    equity_value("close_price"),
                    equity_value("pre_close"),
                    row["pct_chg"],
                    equity_value("volume"),
                    amount,
                    row["source_name"],
                    row["created_at"],
                    row["updated_at"],
                )
            )
        return self._scoped_result(
            rows=typed,
            source=source,
            scope=scope,
            requested_keys=self._requested_keys(scope, start_date, end_date),
            returned_keys=(f"{row.stock_id}@{row.trade_date}" for row in typed),
            diagnostics=diagnostics,
        )

    def read_index_daily(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[IndexDailyRow]:
        source = "index_daily_kline:akshare"
        invalid = self._validate_request(
            start_date=start_date,
            end_date=end_date,
            scope=scope,
            purpose=purpose,
            identifier_pattern=_INDEX_ID,
        )
        if invalid:
            return self._blocked(source, scope, invalid)
        if scope.kind is ScopeKind.EMPTY:
            return self._empty(source, scope)
        params: list[Any] = [start_date, end_date]
        filter_sql = ""
        if scope.kind is ScopeKind.IDS:
            parts = [identifier.split(":", 1) for identifier in scope.identifiers]
            filter_sql = " AND (market, index_code) IN (" + ",".join(["(%s,%s)"] * len(parts)) + ")"
            params.extend(value for pair in parts for value in pair)
        try:
            rows = self._query(
                """
                SELECT index_code, market, trade_date, index_name, open, high, low,
                       close, pre_close, pct_chg, volume, amount, source,
                       created_at, updated_at
                FROM index_daily_kline
                WHERE trade_date BETWEEN %s AND %s AND lower(source) = 'akshare'
                """ + filter_sql + " ORDER BY trade_date, market, index_code, updated_at NULLS LAST",
                params,
            )
        except Exception as error:
            return self._failed(source, scope, error)
        unique, conflicts = self._unique_rows(rows, ("trade_date", "market", "index_code", "source"))
        diagnostics = list(conflicts)
        typed: list[IndexDailyRow] = []
        for row in unique:
            pre_close, pct_chg, amount_yuan, field_diagnostics = (
                self._blocked_index_b_fields(row)
            )
            diagnostics.extend(field_diagnostics)
            prices: dict[str, Decimal | None] = {}
            for price_field in ("open", "high", "low", "close"):
                try:
                    prices[price_field] = normalize_index_price(row[price_field])
                except ValueError as exc:
                    prices[price_field] = None
                    diagnostics.append(Diagnostic(
                        "BLOCKED_INDEX_PRICE_PRECISION", str(exc), price_field,
                        (row["market"], row["index_code"], row["trade_date"])))

            typed.append(
                IndexDailyRow(
                    f"{row['market']}:{row['index_code']}",
                    row["market"],
                    row["index_code"],
                    row["trade_date"],
                    row["index_name"] or None,
                    prices["open"],
                    prices["high"],
                    prices["low"],
                    prices["close"],
                    pre_close,
                    pct_chg,
                    row["volume"],
                    amount_yuan,
                    row["source"],
                    row["created_at"],
                    row["updated_at"],
                )
            )
        return self._scoped_result(
            rows=typed,
            source=source,
            scope=scope,
            requested_keys=self._requested_keys(scope, start_date, end_date),
            returned_keys=(f"{row.index_id}@{row.trade_date}" for row in typed),
            diagnostics=diagnostics,
        )

    def read_equity_basic(self, *, start_date: date, end_date: date, scope: Scope, purpose: str) -> ReadResult[EquityBasicRow]:
        source = "stock_daily_basic_snapshot:tushare.daily_basic"
        invalid = self._validate_request(start_date=start_date, end_date=end_date, scope=scope, purpose=purpose, identifier_pattern=_EQUITY_ID)
        if invalid:
            return self._blocked(source, scope, invalid)
        if scope.kind is ScopeKind.EMPTY:
            return self._empty(source, scope)
        trading_dates: tuple[date, ...] = ()
        if scope.kind is ScopeKind.IDS:
            try:
                trading_dates, calendar_diagnostic = self._sse_trading_dates(
                    start_date, end_date
                )
            except Exception as error:
                return self._failed(source, scope, error)
            if calendar_diagnostic:
                return ReadResult(
                    (),
                    AvailabilityStatus.UNKNOWN.value,
                    source,
                    scope,
                    diagnostics=(calendar_diagnostic,),
                )
        clause, scope_params = self._scope_sql(scope, "stock_id")
        try:
            rows = self._query(
                """SELECT trade_date, stock_id, turnover_rate, turnover_rate_f,
                          volume_ratio, float_share, source_name, created_at, updated_at
                   FROM stock_daily_basic_snapshot
                   WHERE trade_date BETWEEN %s AND %s
                     AND source_name = 'tushare.daily_basic'""" + clause + " ORDER BY trade_date, stock_id, updated_at NULLS LAST",
                (start_date, end_date, *scope_params),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        unique, conflicts = self._unique_rows(rows, ("trade_date", "stock_id", "source_name"))
        typed = tuple(EquityBasicRow(r["stock_id"], r["trade_date"], r["turnover_rate"], r["turnover_rate_f"], r["volume_ratio"], r["float_share"], r["source_name"], r["created_at"], r["updated_at"]) for r in unique)
        return self._scoped_result(
            rows=typed,
            source=source,
            scope=scope,
            requested_keys=self._requested_keys_for_dates(scope, trading_dates),
            returned_keys=(f"{row.stock_id}@{row.trade_date}" for row in typed),
            diagnostics=conflicts,
        )

    def read_adjustment_factor(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
        strict_pit: bool = False,
    ) -> ReadResult[AdjustmentFactorRow]:
        source = "stock_adj_factor_daily:tushare"
        invalid = self._validate_request(start_date=start_date, end_date=end_date, scope=scope, purpose=purpose, identifier_pattern=_EQUITY_ID)
        if invalid:
            return self._blocked(source, scope, invalid)
        if scope.kind is ScopeKind.EMPTY:
            return self._empty(source, scope)
        if strict_pit:
            return ReadResult((), "UNKNOWN", source, scope, diagnostics=(Diagnostic("UNKNOWN_KNOWN_AT", "adjustment factors have no known_at column"),), read_semantics="PIT_REJECTED")
        clause, scope_params = self._scope_sql(scope, "ts_code")
        try:
            rows = self._query(
                "SELECT ts_code, trade_date, adj_factor FROM stock_adj_factor_daily WHERE trade_date BETWEEN %s AND %s" + clause + " ORDER BY trade_date, ts_code",
                (start_date, end_date, *scope_params),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        unique, conflicts = self._unique_rows(rows, ("trade_date", "ts_code"))
        typed: list[AdjustmentFactorRow] = []
        diagnostics = list(conflicts)
        for row in unique:
            factor = Decimal(str(row["adj_factor"]))
            if not factor.is_finite() or factor <= 0:
                diagnostics.append(Diagnostic("INVALID_ADJUSTMENT_FACTOR", "factor must be finite and positive", "factor", (row["ts_code"], row["trade_date"])))
                continue
            typed.append(AdjustmentFactorRow(row["ts_code"], row["trade_date"], factor))
        return self._scoped_result(
            rows=typed,
            source=source,
            scope=scope,
            requested_keys=self._requested_keys(scope, start_date, end_date),
            returned_keys=(f"{row.stock_id}@{row.trade_date}" for row in typed),
            diagnostics=diagnostics,
        )

    def read_security_attributes(self, *, trade_date: date, scope: Scope, purpose: str) -> ReadResult[SecurityAttributeRow]:
        source = "stock_listing+stock_name_change"
        invalid = self._validate_request(start_date=trade_date, end_date=trade_date, scope=scope, purpose=purpose, identifier_pattern=_EQUITY_ID)
        if invalid:
            return self._blocked(source, scope, invalid)
        if scope.kind is ScopeKind.EMPTY:
            return self._empty(source, scope)
        clause, scope_params = self._scope_sql(scope, "sl.ts_code")
        try:
            rows = self._query(
                """
                SELECT sl.ts_code, sl.list_date, sl.delist_date, sl.list_status,
                       sl.loaded_at, sl.name AS listing_name,
                       nc.name AS historical_name, nc.start_date AS name_start,
                       nc.loaded_at AS name_loaded_at
                FROM stock_listing sl
                LEFT JOIN stock_name_change nc ON nc.ts_code = sl.ts_code
                  AND nc.start_date <= %s AND (nc.end_date IS NULL OR nc.end_date >= %s)
                WHERE 1=1
                """ + clause + " ORDER BY sl.ts_code, nc.start_date",
                (trade_date, trade_date, *scope_params),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            grouped.setdefault(row["ts_code"], []).append(row)
        diagnostics: list[Diagnostic] = []
        typed: list[SecurityAttributeRow] = []
        for stock_id, candidates in grouped.items():
            names = {(r["historical_name"], r["name_start"]) for r in candidates if r["historical_name"]}
            if len(names) > 1:
                diagnostics.append(Diagnostic("CONFLICT_EFFECTIVE_INTERVAL", "multiple historical names are effective", "name", (stock_id, trade_date)))
                name = name_start = None
                name_source = None
            elif names:
                name, name_start = next(iter(names))
                name_source = "stock_name_change"
            else:
                name = None
                name_start = None
                name_source = None
                diagnostics.append(Diagnostic("UNKNOWN_NAME", "no evidenced historical name", "name", (stock_id, trade_date)))
            base = candidates[0]
            typed.append(SecurityAttributeRow(stock_id, trade_date, base["list_date"], base["delist_date"], base["list_status"], name, name_source, name_start, base["loaded_at"]))
        return self._scoped_result(
            rows=typed,
            source=source,
            scope=scope,
            requested_keys=self._requested_keys(scope, trade_date, trade_date),
            returned_keys=(f"{row.stock_id}@{row.trade_date}" for row in typed),
            diagnostics=diagnostics,
        )

    def read_theme_members(self, *, trade_date: date, subject_ids: Sequence[str], purpose: str) -> ReadResult[ThemeMemberRow]:
        scope = Scope.ids(*subject_ids) if subject_ids else Scope.empty()
        source = "subject_stock_daily_snapshot"
        invalid = self._validate_request(
            start_date=trade_date,
            end_date=trade_date,
            scope=scope,
            purpose=purpose,
        )
        if invalid:
            return self._blocked(source, scope, invalid)
        if scope.kind is ScopeKind.EMPTY:
            return self._empty(source, scope)
        try:
            rows = self._query(
                """SELECT trade_date, subject_key, stock_id, stock_name, subject_name,
                          ingest_batch_id, created_at, updated_at
                   FROM subject_stock_daily_snapshot
                   WHERE trade_date = %s AND subject_key = ANY(%s)
                   ORDER BY subject_key, stock_id, ingest_batch_id""",
                (trade_date, list(subject_ids)),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        unique, conflicts = self._unique_rows(rows, ("trade_date", "subject_key", "stock_id", "ingest_batch_id"))
        typed = tuple(ThemeMemberRow(r["subject_key"], r["stock_id"], r["trade_date"], r["stock_name"] or None, r["subject_name"] or None, r["ingest_batch_id"], r["created_at"], r["updated_at"]) for r in unique)
        return self._scoped_result(
            rows=typed,
            source=source,
            scope=scope,
            requested_keys=self._requested_keys(scope, trade_date, trade_date),
            returned_keys=(f"{row.subject_source_id}@{row.member_date}" for row in typed),
            diagnostics=conflicts,
        )

    def read_theme_directory(self, *, scope: Scope, purpose: str) -> ReadResult[ThemeDirectoryRow]:
        source = "jyhf_subject_node_staging"
        invalid = self._validate_request(start_date=date.min, end_date=date.max, scope=scope, purpose=purpose)
        if invalid:
            return self._blocked(source, scope, invalid)
        if scope.kind is ScopeKind.EMPTY:
            return self._empty(source, scope)
        clause, scope_params = self._scope_sql(scope, "subject_key")
        try:
            rows = self._query(
                """SELECT subject_key, name, level, parent_subject_key, ancestors,
                          source_system, source_version, ingest_batch_id
                   FROM jyhf_subject_node_staging WHERE 1=1""" + clause + " ORDER BY subject_key, source_version, ingest_batch_id",
                scope_params,
            )
        except Exception as error:
            return self._failed(source, scope, error)
        unique, conflicts = self._unique_rows(rows, ("subject_key", "source_system", "source_version", "ingest_batch_id"))
        typed = tuple(ThemeDirectoryRow(r["subject_key"], r["name"], r["level"], r["parent_subject_key"], r["ancestors"], r["source_system"], r["source_version"], r["ingest_batch_id"]) for r in unique)
        diagnostics = conflicts  # L2/L3 identity port; official L1 is read_official_l1_catalog (§5.1 erratum)
        return ReadResult(typed, "PARTIAL", source, scope, diagnostics=diagnostics)

    def _database_identity(self) -> str:
        rows = self._query(U01_DATABASE_IDENTITY_SQL, ())
        if len(rows) != 1 or not rows[0]["host"] or not rows[0]["port"]:
            raise RuntimeError("database identity unavailable")
        r = rows[0]
        return f"{r['host']}:{r['port']}/{r['database_name']}"

    @staticmethod
    def _purpose_diag(purpose: str) -> Diagnostic | None:
        # Snapshot/hotspot ports take no Scope; registered shape: a
        # non-empty purpose is required, scope permission is not re-invented.
        if not isinstance(purpose, str) or not purpose.strip():
            return Diagnostic("PURPOSE_REQUIRED", "a non-empty purpose is required")
        return None

    def read_official_l1_catalog(self, *, verified_batch_id: str, purpose: str, expected_content_hash: str) -> OfficialL1CatalogSnapshot:
        """§5.1/§5.2: explicit batch, hash recomputed in-port; the signed
        expected hash is injected by the assembly (never hardcoded here)
        and a mismatch blocks the whole chain.  Empty / hash mismatch /
        read failure are distinct."""
        read_at = datetime.now(timezone.utc)
        bad = self._purpose_diag(purpose)
        if bad or not verified_batch_id.strip() or not expected_content_hash.strip():
            return OfficialL1CatalogSnapshot("BLOCKED", (), None, read_at, (bad or Diagnostic("M01_OFFICIAL_CATALOG_BLOCKED", "verified_batch_id and expected_content_hash are required"),))
        try:
            identity = self._database_identity()
            raw = self._query(U01_OFFICIAL_L1_CATALOG_SQL, (verified_batch_id,))
        except Exception as error:
            return OfficialL1CatalogSnapshot("FAILED", (), None, read_at, (Diagnostic("FAILED_SOURCE", f"official catalog read failed: {type(error).__name__}"),))
        if not raw:
            return OfficialL1CatalogSnapshot("BLOCKED", (), None, read_at, (Diagnostic("M01_OFFICIAL_CATALOG_EMPTY", f"no official L1 rows for batch {verified_batch_id!r}; empty catalog is a contract error"),))
        rows = tuple(OfficialL1CatalogRow(r["subject_key"], r["subject_name"], r["parent_subject_key"], r["node_level"], r["source_type"], r["ingest_batch_id"]) for r in raw)
        content_hash = hash_row_stream([asdict(r) for r in rows], SNAPSHOT_HASH_SPECS["official_root_catalog_v1"])
        content = SnapshotContentIdentity("official_root_catalog_v1", verified_batch_id, "official_root_catalog_v1", len(rows), content_hash, identity)
        if content_hash != expected_content_hash:
            return OfficialL1CatalogSnapshot("BLOCKED", (), content, read_at, (Diagnostic("M01_OFFICIAL_CATALOG_HASH_MISMATCH", f"signed catalog hash mismatch: expected={expected_content_hash}, actual={content_hash}, rows={len(rows)}"),))
        return OfficialL1CatalogSnapshot("COMPLETE", rows, content, read_at)

    def read_taxonomy_edges(self, *, purpose: str, signed_row_count: int | None = None, signed_content_hash: str | None = None) -> TaxonomyEdgesSnapshot:
        """§5.1/§5.2: full edge table projected to taxonomy_v1 (id dropped,
        nothing else trimmed), RUN_BOUND content-addressed snapshot; the
        signed anchors are injected for the difference diagnostic only."""
        read_at = datetime.now(timezone.utc)
        bad = self._purpose_diag(purpose)
        if bad:
            return TaxonomyEdgesSnapshot("BLOCKED", (), None, read_at, (bad,))
        try:
            identity = self._database_identity()
            raw = self._query(U01_TAXONOMY_EDGES_SQL, ())
        except Exception as error:
            return TaxonomyEdgesSnapshot("FAILED", (), None, read_at, (Diagnostic("FAILED_SOURCE", f"taxonomy edges read failed: {type(error).__name__}"),))
        if not raw:
            return TaxonomyEdgesSnapshot("BLOCKED", (), None, read_at, (Diagnostic("M01_TAXONOMY_EDGES_EMPTY", "taxonomy edge table is empty; empty edge set is a contract error"),))
        rows = tuple(TaxonomyEdgeRow(r["parent_subject_key"], r["child_subject_key"], r["relation_type"], r["source_file"]) for r in raw)
        content_hash = hash_row_stream([asdict(r) for r in rows], SNAPSHOT_HASH_SPECS["taxonomy_v1"])
        detail = f"{RUN_BOUND_SNAPSHOT_NOT_PUBLICATION}: rows={len(rows)}, content_hash={content_hash}"
        if signed_row_count is not None or signed_content_hash is not None:
            detail += f"; signed_rows={signed_row_count}, row_delta={len(rows) - signed_row_count if signed_row_count is not None else None}, signed_content_hash={signed_content_hash}"
        content = SnapshotContentIdentity(
            "taxonomy_v1", f"taxonomy_v1:{content_hash}", "taxonomy_v1", len(rows),
            content_hash, identity, binding_annotation=RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
            diagnostics=(Diagnostic(RUN_BOUND_SNAPSHOT_NOT_PUBLICATION, detail),),
        )
        return TaxonomyEdgesSnapshot("COMPLETE", rows, content, read_at)

    def read_official_hotspots(self, *, trade_date: date, batch_id: str | None, purpose: str) -> HotspotBatchReadResult:
        """§3/§4 snapshot_agg single-source credential gate, completed inside
        M01 (mixed day/source, multiple runs, non-ok or count mismatch all
        block the whole batch).  B-3: rank=None (no rank column exists),
        heat_score=str(heat); the structured credential rides the result."""
        def blocked(code: str, message: str) -> HotspotBatchReadResult:
            return HotspotBatchReadResult(ArtifactStatus.BLOCKED, None, "snapshot_agg", (), diagnostics=(Diagnostic(code, message, key=(trade_date.isoformat(),)),))
        bad = self._purpose_diag(purpose)
        if bad:
            return HotspotBatchReadResult(ArtifactStatus.BLOCKED, None, "snapshot_agg", (), diagnostics=(bad,))
        try:
            runs = self._query(
                """SELECT id, trade_date, provider::text AS provider, status::text AS status,
                          affected_rows, warnings_json, finished_at
                   FROM subject_rank_daily_build_run WHERE trade_date = %s
                   ORDER BY finished_at ASC NULLS LAST, id ASC""", (trade_date,))
            raw = self._query(
                """SELECT subject_key::text AS subject_key, rank_date, heat,
                          source_system::text AS source_system
                   FROM subject_rank_daily WHERE rank_date = %s
                   ORDER BY heat DESC NULLS LAST, subject_key ASC NULLS FIRST""", (trade_date,))
        except Exception as error:
            return HotspotBatchReadResult(ArtifactStatus.FAILED, None, "snapshot_agg", (), diagnostics=(Diagnostic("FAILED_SOURCE", f"hotspot read failed: {type(error).__name__}"),))
        if not runs:
            return blocked("M01_HOTSPOT_CREDENTIAL_BLOCKED", "expected exactly one build run, got 0")
        if len(runs) == 1:
            run = runs[0]
            if run["provider"] != "snapshot_agg" or run["status"] != "ok":
                return blocked("M01_HOTSPOT_CREDENTIAL_BLOCKED", f"build run provider/status is {run['provider']!r}/{run['status']!r}")
        else:
            # Allow idempotent no-op skip re-invocations (status='ok_existing')
            # strictly after a single authoritative status='ok' build run under
            # the same snapshot_agg provider and identical affected_rows; any
            # duplicate 'ok' run, failed run, wrong provider, or row mismatch
            # stays fail-closed BLOCKED.
            ok_runs = [r for r in runs if r["status"] == "ok"]
            noop_runs = [r for r in runs if r["status"] == "ok_existing"]
            if (len(ok_runs) != 1
                    or len(ok_runs) + len(noop_runs) != len(runs)
                    or any(r["provider"] != "snapshot_agg" for r in runs)
                    or any(r["affected_rows"] != len(raw) for r in runs)
                    or any(r["id"] <= ok_runs[0]["id"] for r in noop_runs)):
                return blocked("M01_HOTSPOT_CREDENTIAL_BLOCKED", f"expected exactly one build run, got {len(runs)}")
            run = ok_runs[0]
        if run["affected_rows"] != len(raw):
            return blocked("M01_HOTSPOT_CREDENTIAL_BLOCKED", f"affected_rows={run['affected_rows']} != row_count={len(raw)}")
        if any(r["source_system"] != "snapshot_agg" for r in raw):
            return blocked("M01_HOTSPOT_CREDENTIAL_BLOCKED", "hotspot rows are not single-source snapshot_agg")
        if any(r["rank_date"] != trade_date for r in raw):
            return blocked("M01_HOTSPOT_CREDENTIAL_BLOCKED", "hotspot rows mix trade dates")
        synthesized = f"snapshot_agg:{trade_date.isoformat()}:{run['id']}"
        if batch_id is not None and batch_id != synthesized:
            return blocked("M01_HOTSPOT_CREDENTIAL_BLOCKED", f"requested batch_id {batch_id!r} != credential batch {synthesized!r}")
        warnings_raw = run["warnings_json"]
        if isinstance(warnings_raw, str):
            warnings_raw = json.loads(warnings_raw)
        credential = HotspotBatchCredential(
            provider=run["provider"], run_id=run["id"], status=run["status"],
            affected_rows=run["affected_rows"], row_count=len(raw),
            warnings=tuple(str(w) for w in (warnings_raw or ())),
            finished_at=run["finished_at"],
        )
        records = tuple(
            RawHotspotRecord(r["subject_key"], "snapshot_agg", synthesized, trade_date,
                             rank=None, heat_score=None if r["heat"] is None else str(r["heat"]))
            for r in raw
        )
        return HotspotBatchReadResult(ArtifactStatus.COMPLETE, synthesized, "snapshot_agg", records, credential=credential)

    def read_moneyflow(self, *, start_date: date, end_date: date, scope: Scope, purpose: str) -> ReadResult[MoneyflowRow]:
        source = "stock_fund_flow_daily:tushare/moneyflow/order_size_flow"
        invalid = self._validate_request(start_date=start_date, end_date=end_date, scope=scope, purpose=purpose, identifier_pattern=_EQUITY_ID)
        if invalid:
            return self._blocked(source, scope, invalid)
        if scope.kind is ScopeKind.EMPTY:
            return self._empty(source, scope)
        clause, scope_params = self._scope_sql(scope, "ts_code")
        try:
            rows = self._query(
                """SELECT trade_date, ts_code, buy_elg_amount_yuan, buy_lg_amount_yuan,
                          sell_elg_amount_yuan, sell_lg_amount_yuan, available_at,
                          collected_at, created_at, source_name, source_endpoint,
                          source_version, semantic_type, quality, not_owner_identity
                   FROM stock_fund_flow_daily
                   WHERE trade_date BETWEEN %s AND %s
                     AND source_name = 'tushare' AND source_endpoint = 'moneyflow'
                     AND semantic_type = 'order_size_flow' AND quality = 'OK'""" + clause + " ORDER BY trade_date, ts_code, source_version, collected_at",
                (start_date, end_date, *scope_params),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        unique, conflicts = self._unique_rows(rows, ("trade_date", "ts_code", "source_name", "source_endpoint", "semantic_type"))
        typed = tuple(
            MoneyflowRow(
                r["ts_code"], r["trade_date"], r["buy_elg_amount_yuan"], r["buy_lg_amount_yuan"],
                r["sell_elg_amount_yuan"], r["sell_lg_amount_yuan"], r["available_at"], r["collected_at"],
                r["created_at"], r["source_name"], r["source_endpoint"], r["source_version"],
                r["semantic_type"], r["quality"], r["not_owner_identity"],
            )
            for r in unique
        )
        diagnostics = list(conflicts)
        for row in typed:
            if None in (row.buy_elg_yuan, row.buy_lg_yuan, row.sell_elg_yuan, row.sell_lg_yuan):
                diagnostics.append(Diagnostic("MONEYFLOW_COMPONENT_MISSING", "all four amount components are required", key=(row.stock_id, row.trade_date)))
        return self._scoped_result(
            rows=typed,
            source=source,
            scope=scope,
            requested_keys=self._requested_keys(scope, start_date, end_date),
            returned_keys=(f"{row.stock_id}@{row.trade_date}" for row in typed),
            diagnostics=diagnostics,
        )

    def read_raw_news(self, *, start_date: date, end_date: date, source_name: str, purpose: str, strict_pit: bool = False) -> ReadResult[RawNewsRow]:
        scope = Scope.ids(source_name)
        source = "news_raw"
        invalid = self._validate_request(
            start_date=start_date,
            end_date=end_date,
            scope=scope,
            purpose=purpose,
        )
        if invalid:
            return self._blocked(source, scope, invalid)
        if not source_name:
            return self._blocked(source, scope, Diagnostic("INVALID_REQUEST", "source is required"))
        if strict_pit:
            return ReadResult((), "UNKNOWN", source, scope, diagnostics=(Diagnostic("BLOCKED_TIME_PROFILE", "publish_time has no evidenced timezone"),), read_semantics="PIT_REJECTED")
        try:
            rows = self._query(
                """SELECT id, news_id, title, content, source, publish_date,
                          publish_time, url, created_at, updated_at
                   FROM news_raw
                   WHERE publish_date BETWEEN %s AND %s AND source = %s
                   ORDER BY publish_date, publish_time, id""",
                (start_date, end_date, source_name),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        typed = tuple(RawNewsRow(str(r["news_id"] or r["id"]), r["title"], r["content"], r["source"], r["publish_date"], r["publish_time"], r["url"], r["created_at"], r["updated_at"]) for r in rows)
        diagnostics = (Diagnostic("TZ_UNVERIFIED", "publish_time timezone is unverified"),) if typed else ()
        return ReadResult(typed, "PARTIAL" if diagnostics else "OK", source, scope, diagnostics=diagnostics)

    def read_jiuyan_batch(self, *, trade_date: date, batch_id: str | None, purpose: str) -> ReadResult[JiuyanBatchRow]:
        scope = Scope.ids(batch_id) if batch_id else Scope.all()
        source = "jiuyan_attribution_raw"
        invalid = self._validate_request(
            start_date=trade_date,
            end_date=trade_date,
            scope=scope,
            purpose=purpose,
        )
        if invalid:
            return self._blocked(source, scope, invalid)
        if batch_id is None:
            return self._blocked(source, scope, Diagnostic("EXPLICIT_VERSION_REQUIRED", "batch_id is required; batches are never merged"))
        try:
            batches = self._query(
                """SELECT batch_id, trade_date, source_file, source_sha256, imported_at,
                          group_count, member_count, status
                   FROM jiuyan_attribution_import_batch
                   WHERE trade_date = %s AND batch_id = %s AND status = 'committed'""",
                (trade_date, batch_id),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        if not batches:
            return ReadResult((), "UNKNOWN", source, scope, diagnostics=(Diagnostic("UNKNOWN_BATCH", "no committed batch matches the request"),))
        if len(batches) != 1:
            return ReadResult((), "UNKNOWN", source, scope, diagnostics=(Diagnostic("CONFLICT_DUPLICATE_KEY", "multiple batch headers match"),))
        try:
            groups = self._query(
                """SELECT group_index, action_field_id, field_name, reported_count,
                          reason, raw_group_json
                   FROM jiuyan_attribution_raw_group WHERE batch_id = %s ORDER BY group_index""",
                (batch_id,),
            )
            members = self._query(
                """SELECT group_index, member_index, source_stock_code, stock_code,
                          exchange_prefix, stock_name, expound, raw_item_json
                   FROM jiuyan_attribution_raw_member
                   WHERE batch_id = %s ORDER BY group_index, member_index""",
                (batch_id,),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        header = batches[0]
        typed_groups = tuple(JiuyanGroup(r["group_index"], r["action_field_id"], r["field_name"], r["reported_count"], r["reason"], r["raw_group_json"]) for r in groups)
        typed_members = tuple(JiuyanMember(r["group_index"], r["member_index"], r["source_stock_code"], r["stock_code"].strip() if r["stock_code"] else None, r["exchange_prefix"], r["stock_name"], r["expound"], r["raw_item_json"]) for r in members)
        diagnostics: list[Diagnostic] = []
        if len(typed_groups) != header["group_count"] or len(typed_members) != header["member_count"]:
            diagnostics.append(Diagnostic("CONFLICT_DECLARED_COUNTS", "batch header counts disagree with raw rows"))
        batch = JiuyanBatchRow(str(header["batch_id"]), header["trade_date"], header["source_file"], header["source_sha256"].strip(), header["imported_at"], header["group_count"], header["member_count"], header["status"], typed_groups, typed_members)
        return self._scoped_result(
            rows=(batch,),
            source=source,
            scope=scope,
            requested_keys=self._requested_keys(scope, trade_date, trade_date),
            returned_keys=(f"{batch.batch_id}@{batch.trade_date}",),
            diagnostics=diagnostics,
        )

    def read_jyhf_raw(self, *, start_at: datetime, end_at: datetime, endpoint_key: str, purpose: str) -> ReadResult[JyhfRawCaptureRow]:
        scope = Scope.ids(endpoint_key)
        source = "jyhf_market_raw_capture"
        if start_at > end_at:
            return self._blocked(source, scope, Diagnostic("INVALID_TIME_WINDOW", "start_at is after end_at"))
        invalid = self._validate_request(
            start_date=start_at.date(),
            end_date=end_at.date(),
            scope=scope,
            purpose=purpose,
        )
        if invalid:
            return self._blocked(source, scope, invalid)
        if not endpoint_key:
            return self._blocked(source, scope, Diagnostic("INVALID_REQUEST", "endpoint is required"))
        try:
            rows = self._query(
                """SELECT id, captured_at, endpoint_key, endpoint, request_params,
                          response_hash, raw_json, parse_status
                   FROM jyhf_market_raw_capture
                   WHERE captured_at BETWEEN %s AND %s AND endpoint_key = %s
                   ORDER BY captured_at, id""",
                (start_at, end_at, endpoint_key),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        typed = tuple(JyhfRawCaptureRow(r["id"], r["captured_at"], r["endpoint_key"], r["endpoint"], r["request_params"], r["response_hash"], r["raw_json"], r["parse_status"]) for r in rows)
        diagnostics = (Diagnostic("UNKNOWN_OFFICIAL_HOTSPOT_ENTRYPOINT", "raw capture is not an official hotspot match"),)
        return ReadResult(typed, "PARTIAL", source, scope, diagnostics=diagnostics)

    # -- Stage-2 read-only ports (13-item ruling items 7/12, DF-07 B8/B9) --

    def discover_jiuyan_committed_batch(
        self, *, trade_date: date, purpose: str
    ) -> ReadResult[JiuyanCommittedBatchHeader]:
        """trade_date -> committed batch header only (identity/counts/SHA).

        0 batches UNKNOWN, many BLOCKED; ORDER BY only makes the diagnostic
        deterministic -- the first row is never taken, no latest/MAX guess.
        Raw text still goes through the explicit-batch read_jiuyan_batch.
        """
        scope = Scope.all()
        source = "jiuyan_attribution_import_batch"
        invalid = self._validate_request(
            start_date=trade_date, end_date=trade_date, scope=scope, purpose=purpose)
        if invalid:
            return self._blocked(source, scope, invalid)
        try:
            rows = self._query(
                """SELECT batch_id, trade_date, source_sha256, imported_at,
                          group_count, member_count, status
                   FROM jiuyan_attribution_import_batch
                   WHERE trade_date = %s AND status = 'committed'
                   ORDER BY batch_id""",
                (trade_date,),
            )
        except Exception as error:
            return self._failed(source, scope, error)
        if not rows:
            return ReadResult((), "UNKNOWN", source, scope, diagnostics=(
                Diagnostic("UNKNOWN_BATCH", "no committed Jiuyan batch for trade_date",
                           key=(trade_date.isoformat(),)),))
        if len(rows) != 1:
            return ReadResult((), "BLOCKED", source, scope, diagnostics=(
                Diagnostic("BLOCKED_MULTIPLE_COMMITTED_BATCHES",
                           f"expected exactly one committed batch, got {len(rows)}: "
                           + ",".join(str(r["batch_id"]) for r in rows),
                           key=(trade_date.isoformat(),)),))
        r = rows[0]
        header = JiuyanCommittedBatchHeader(
            str(r["batch_id"]), r["trade_date"], str(r["source_sha256"]).strip(),
            r["imported_at"], r["group_count"], r["member_count"], r["status"])
        return ReadResult((header,), "OK", source, scope,
                          requested_keys=(trade_date.isoformat(),),
                          returned_keys=(header.batch_id,))

    def read_ths_hot_reasons(
        self, *, trade_date: date, stock_codes: Sequence[str], purpose: str
    ) -> ThsHotReasonSnapshot:
        """Same-day THS reasons, mf SQL_ATTR_THS caliber (market_feedback_calc.py
        SHA-256 0ab901c3e1db1a49bb3d934eddcd244907775aada01784d3a91a8fe1dac6e231),
        plus trade_date/source_name primary-key identity.  Bare 6-digit codes
        only; the caller must first prove code6 -> stock_id unique in its
        target set.  Duplicate source rows are kept, never picked between.
        Empty targets are a legal empty snapshot, distinct from BLOCKED.
        """
        scope = Scope.all()
        invalid = self._validate_request(
            start_date=trade_date, end_date=trade_date, scope=scope, purpose=purpose)
        if invalid:
            return ThsHotReasonSnapshot("BLOCKED", trade_date, (), None, (invalid,))
        codes = tuple(stock_codes)
        if len(set(codes)) != len(codes) or any(
                not isinstance(c, str) or not re.fullmatch(r"[0-9]{6}", c) for c in codes):
            return ThsHotReasonSnapshot("BLOCKED", trade_date, (), None, (
                Diagnostic("INVALID_STOCK_CODE_6",
                           "stock_codes must be unique bare 6-digit codes"),))
        if not codes:
            return ThsHotReasonSnapshot(
                "COMPLETE", trade_date, (),
                _stage2_content_hash("THS_HOT_REASONS", trade_date, ()), ())
        try:
            rows = self._query(
                """SELECT trade_date, stock_code AS code6, source_name, reason_raw,
                          reason_tags, created_at AS collected_at
                   FROM ths_hot_reason_snapshot
                   WHERE trade_date = %s::date AND stock_code = ANY(%s::text[])
                   ORDER BY stock_code, source_name""",
                (trade_date, list(codes)),
            )
        except Exception as error:
            return ThsHotReasonSnapshot("FAILED", trade_date, (), None, (
                Diagnostic("FAILED_SOURCE", f"source read failed: {type(error).__name__}"),))
        typed: list[ThsHotReasonRow] = []
        for r in rows:
            tags = r["reason_tags"]
            if isinstance(tags, str):
                try:
                    tags = json.loads(tags)
                except ValueError:
                    tags = None
            if (not isinstance(tags, list)
                    or any(not isinstance(t, str) or not t.strip() for t in tags)):
                return ThsHotReasonSnapshot("BLOCKED", trade_date, (), None, (
                    Diagnostic("THS_REASON_TAGS_INVALID",
                               "reason_tags must be a list of non-blank strings",
                               key=(str(r["code6"]), str(r["source_name"]))),))
            typed.append(ThsHotReasonRow(
                code6=str(r["code6"]), reason_raw=r["reason_raw"],
                reason_tags=tuple(tags), collected_at=r["collected_at"],
                trade_date=r["trade_date"], source_name=r["source_name"]))
        return ThsHotReasonSnapshot(
            "COMPLETE", trade_date, tuple(typed),
            _stage2_content_hash("THS_HOT_REASONS", trade_date,
                                 [asdict(t) for t in typed]), ())

    def read_df07_limit_facts(
        self, *, trade_date: date, purpose: str,
        connection: Any | None = None,
        board_code_table: BoardCodeTableBinding | None = None,
    ) -> Df07LimitFactsSnapshot:
        """DF-07 per-stock limit facts for one SSE trading day.

        SQL transcribed from mf SQL_CALENDAR + SQL_FACT_INPUTS
        (market_feedback_calc.py, KB origin/main
        654a66a72e7e443323fbc624938c8c146c7c15d3, SHA-256
        0ab901c3e1db1a49bb3d934eddcd244907775aada01784d3a91a8fe1dac6e231):
        tushare% daily bars with exact-tushare priority (a stated caliber
        difference from read_equity_daily's exact source), listing,
        name_change and the four same-day name sources in one read.
        Registered structural difference from mf: the fact universe is
        same-day bars UNION stock_listing list_status='L', so a listed
        stock with no bar is UNKNOWN/NO_BAR (never a halt claim) instead
        of absent.  Calendar basis is SSE only and disclosed as such;
        SZSE/BSE calendars are not proven.  By default no proven-main supply
        exists, so code-pattern ELSE boards stay UNKNOWN.  Only an explicit
        ``board_code_table`` classifies ``.SH`` rows (closed table, effective
        range checked, outside-table UNKNOWN) and enters the content-hash
        preimage; default callers keep identical rows and hashes.  An explicit
        ``connection`` (from :meth:`read_only_transaction`) keeps several days
        in one read-only transaction.
        """
        from zoneinfo import ZoneInfo

        def blocked(diag: Diagnostic) -> Df07LimitFactsSnapshot:
            return Df07LimitFactsSnapshot(
                "BLOCKED", trade_date, (), None, DF07_CALENDAR_BASIS, (diag,))

        invalid = self._validate_request(
            start_date=trade_date, end_date=trade_date, scope=Scope.all(), purpose=purpose)
        if invalid:
            return blocked(invalid)
        if board_code_table is not None and (
                not board_code_table.ref.strip() or not board_code_table.rows
                or any(r.board not in ("MAIN", "STAR_688")
                       or r.exchange != "SSE" or r.suffix != ".SH"
                       or len(r.prefix3) != 3 or not r.prefix3.isdigit()
                       or (r.effective_to is not None
                           and r.effective_to < r.effective_from)
                       for r in board_code_table.rows)
                or len({(r.exchange, r.suffix, r.prefix3)
                        for r in board_code_table.rows}) != len(board_code_table.rows)):
            return blocked(Diagnostic("DF07_BOARD_CODE_TABLE_INVALID",
                                      "explicit board code table is not closed/valid"))
        try:
            cal_rows = self._query(
                """SELECT c.cal_date, c.is_open, c.pretrade_date,
                          (SELECT max(p.cal_date) FROM trade_calendar p
                            WHERE p.exchange = c.exchange AND p.is_open = 1
                              AND p.cal_date < c.cal_date) AS prev_open,
                          (SELECT min(n.cal_date) FROM trade_calendar n
                            WHERE n.exchange = c.exchange AND n.is_open = 1
                              AND n.cal_date > c.cal_date) AS next_open
                   FROM trade_calendar c
                   WHERE c.exchange = 'SSE' AND c.cal_date = %s::date""",
                (trade_date,),
                connection=connection,
            )
        except Exception as error:
            return Df07LimitFactsSnapshot("FAILED", trade_date, (), None,
                                          DF07_CALENDAR_BASIS, (
                Diagnostic("FAILED_SOURCE", f"calendar read failed: {type(error).__name__}"),))
        if len(cal_rows) != 1:
            return blocked(Diagnostic("DF07_CALENDAR_MISSING",
                                      "trade_calendar has no unique SSE row for trade_date"))
        cal = cal_rows[0]
        if cal["is_open"] not in (0, 1) or cal["prev_open"] is None \
                or cal["pretrade_date"] != cal["prev_open"] or cal["next_open"] is None:
            return blocked(Diagnostic("DF07_CALENDAR_INCONSISTENT",
                                      "SSE calendar row inconsistent (is_open/pretrade/next_open)"))
        if cal["is_open"] == 0:
            return blocked(Diagnostic("NON_TRADING_DAY",
                                      "SSE calendar says trade_date is not a trading day"))
        st_cutoff = datetime.combine(cal["next_open"], time(9, 0),
                                     tzinfo=ZoneInfo("Asia/Shanghai"))
        try:
            rows = self._query(_DF07_FACT_INPUTS_SQL, (trade_date,) * 6, connection=connection)
        except Exception as error:
            return Df07LimitFactsSnapshot("FAILED", trade_date, (), None,
                                          DF07_CALENDAR_BASIS, (
                Diagnostic("FAILED_SOURCE", f"fact read failed: {type(error).__name__}"),))
        # jyhf and the SSE calendar are separate statements on the same
        # connection so no single statement carries the whole DF-07 cost
        # past the 5s guard; semantics are unchanged (see helpers).
        try:
            jyhf_rows = self._query(_DF07_JYHF_SQL, (trade_date,), connection=connection)
        except Exception as error:
            return Df07LimitFactsSnapshot("FAILED", trade_date, (), None,
                                          DF07_CALENDAR_BASIS, (
                Diagnostic("FAILED_SOURCE", f"jyhf fact read failed: {type(error).__name__}"),))
        duplicate = _df07_merge_jyhf(rows, jyhf_rows)
        if duplicate is not None:
            return Df07LimitFactsSnapshot("FAILED", trade_date, (), None,
                                          DF07_CALENDAR_BASIS, (
                Diagnostic("DF07_DUPLICATE_JYHF_CODE6",
                           f"jyhf fact read failed: duplicate code6 {duplicate}"),))
        try:
            calendar_rows = self._query(
                "SELECT cal_date, is_open FROM trade_calendar "
                "WHERE exchange = 'SSE'", (), connection=connection)
        except Exception as error:
            return Df07LimitFactsSnapshot("FAILED", trade_date, (), None,
                                          DF07_CALENDAR_BASIS, (
                Diagnostic("FAILED_SOURCE",
                           f"calendar open-days read failed: {type(error).__name__}"),))
        open_days = sorted(r["cal_date"] for r in calendar_rows if r["is_open"] == 1)
        if not rows:
            return blocked(Diagnostic("DF07_NO_FACT_ROWS",
                                      "no daily bars and no listed stocks for trade_date"))
        seen_ids: set[str] = set()
        seen_codes: dict[str, str] = {}
        typed: list[Df07LimitFactRow] = []
        for r in rows:
            stock_id, code6 = str(r["stock_id"]), str(r["code6"])
            if not _EQUITY_ID.fullmatch(stock_id) or stock_id.split(".")[0] != code6:
                return blocked(Diagnostic("DF07_IDENTITY_INVALID",
                                          f"stock identity {stock_id!r}/{code6!r} invalid",
                                          key=(stock_id,)))
            if stock_id in seen_ids:
                return blocked(Diagnostic("DF07_DUPLICATE_STOCK_ID",
                                          "two fact rows share one stock_id", key=(stock_id,)))
            if code6 in seen_codes:
                return blocked(Diagnostic(
                    "DF07_DUPLICATE_CODE6",
                    f"code6 {code6} maps to {seen_codes[code6]} and {stock_id}",
                    key=(code6,)))
            seen_ids.add(stock_id)
            seen_codes[code6] = stock_id
            names, starts = r["name_change_names"], r["name_change_starts"]
            name_change = list(zip(names, starts)) if names is not None else []
            sources = {
                src: (list(r[f"{src}_names"]), r[f"{src}_as_of"], r[f"{src}_ingested_at"])
                for src in DF07_SOURCE_ORDER if r[f"{src}_names"] is not None
            }
            is_st, st_problem = df07_resolve_st(name_change, sources, st_cutoff)
            board = (_board_from_code_table(stock_id, trade_date, board_code_table)
                     if board_code_table is not None and stock_id.endswith(".SH")
                     else classify_board(stock_id))
            if board is None:
                new_listing, listing_problem = None, "MAIN_BOARD_IDENTITY_UNPROVEN"
            else:
                new_listing, listing_problem = df07_is_new_listing(
                    board=board, trade_date=trade_date, list_date=r["list_date"],
                    listing_open_days=_df07_listing_open_days(
                        r["list_date"], r["calendar_start"], trade_date, open_days),
                    calendar_start=r["calendar_start"])
            status, reasons = df07_lu_status(
                trade_date=trade_date, board=board, close=r["close_price"],
                pre_close=r["pre_close"], is_st=is_st, new_listing=new_listing,
                has_bar=bool(r["has_bar"]), listing_problem=listing_problem,
                st_problem=st_problem)
            typed.append(Df07LimitFactRow(
                stock_id=stock_id, code6=code6, trade_date=trade_date,
                status=status.value, is_st=is_st,
                board=board.value if board is not None else None,
                has_bar=bool(r["has_bar"]), close=r["close_price"],
                pre_close=r["pre_close"], list_date=r["list_date"],
                new_listing=new_listing, reason_codes=tuple(sorted(set(reasons)))))
        typed.sort(key=lambda t: t.stock_id)
        return Df07LimitFactsSnapshot(
            "COMPLETE", trade_date, tuple(typed),
            _stage2_content_hash(
                "DF07_LIMIT_FACTS", trade_date, [asdict(t) for t in typed],
                board_code_table_ref=(board_code_table.ref
                                      if board_code_table is not None else None)),
            DF07_CALENDAR_BASIS,
            (Diagnostic("SSE_ONLY_UNPROVEN_FOR_SZSE_BSE",
                        "next_open and listing open days use the SSE calendar; "
                        "SZSE/BSE calendars are empty and unproven"),))

    def read_df07_high_rows(
        self, *, trade_date: date, purpose: str,
        connection: Any | None = None,
    ) -> tuple[Df07HighRow, ...]:
        """T-day raw highs using exactly the DF-07 ``px`` row selection.

        Same table, same ``tushare%`` set, same DISTINCT ON priority, so a
        caller can require close equality before computing broken-board.
        """
        invalid = self._validate_request(
            start_date=trade_date, end_date=trade_date,
            scope=Scope.all(), purpose=purpose)
        if invalid:
            raise ValueError(f"DF-07 high read refused: {invalid.code}")
        rows = self._query(
            """SELECT DISTINCT ON (stock_id) stock_id, close_price,
                      high_price, source_name
               FROM stock_daily_snapshot
               WHERE trade_date = %s::date AND source_name LIKE 'tushare%%'
               ORDER BY stock_id,
                        CASE WHEN source_name = 'tushare' THEN 0 ELSE 1 END,
                        updated_at DESC NULLS LAST""",
            (trade_date,), connection=connection)
        return tuple(Df07HighRow(str(r["stock_id"]), r["close_price"],
                                 r["high_price"], str(r["source_name"]))
                     for r in rows)


# mf SQL_FACT_INPUTS (see read_df07_limit_facts docstring for source/SHA);
# only structural change is the bars-UNION-listed universe with has_bar.
_DF07_FACT_INPUTS_SQL = """
WITH win AS (
    SELECT (SELECT min(cal_date) FROM trade_calendar WHERE exchange = 'SSE') AS calendar_start,
           (SELECT min(trade_date) FROM stock_daily_snapshot) AS data_start
),
px AS (
    SELECT DISTINCT ON (stock_id) stock_id, split_part(stock_id, '.', 1) AS code6, close_price, pre_close
    FROM stock_daily_snapshot
    WHERE trade_date = %s::date AND source_name LIKE 'tushare%%'
    ORDER BY stock_id, CASE WHEN source_name = 'tushare' THEN 0 ELSE 1 END, updated_at DESC NULLS LAST
),
universe AS (
    SELECT stock_id, code6, close_price, pre_close, true AS has_bar FROM px
    UNION ALL
    SELECT sl.ts_code, split_part(sl.ts_code, '.', 1), NULL, NULL, false
    FROM stock_listing sl
    WHERE sl.list_status = 'L'
      AND NOT EXISTS (SELECT 1 FROM px WHERE px.stock_id = sl.ts_code)
),
snc AS (
    SELECT ts_code, array_agg(name ORDER BY start_date, name) AS names,
           array_agg(start_date ORDER BY start_date, name) AS starts
    FROM stock_name_change
    WHERE start_date <= %s::date AND (end_date IS NULL OR end_date >= %s::date)
    GROUP BY ts_code
),
jy AS (
    SELECT stock_code AS code6, array_agg(DISTINCT stock_name) AS names, max(loaded_at)::text AS as_of,
           max(loaded_at) AS ingested_at
    FROM jiuyan_limitup_attribution_raw
    WHERE trade_date = %s::date AND stock_name <> ''
    GROUP BY stock_code
),
ths AS (
    SELECT stock_code AS code6, array_agg(DISTINCT stock_name) AS names, max(created_at)::text AS as_of,
           max(greatest(created_at, coalesce(updated_at, created_at))) AS ingested_at
    FROM ths_hot_reason_snapshot
    WHERE trade_date = %s::date AND stock_name <> ''
    GROUP BY stock_code
),
em AS (
    SELECT stock_code AS code6, array_agg(DISTINCT stock_name) AS names, max(created_at)::text AS as_of,
           max(created_at) AS ingested_at
    FROM eastmoney_board_pool_daily
    WHERE trade_date = %s::date AND stock_name <> ''
    GROUP BY stock_code
)
SELECT u.stock_id, u.code6, u.close_price, u.pre_close, u.has_bar, win.calendar_start, win.data_start,
       sl.list_date, sl.delist_date,
       snc.names AS name_change_names, snc.starts AS name_change_starts,
       jy.names AS jiuyan_names, jy.as_of AS jiuyan_as_of, jy.ingested_at AS jiuyan_ingested_at,
       ths.names AS ths_names, ths.as_of AS ths_as_of, ths.ingested_at AS ths_ingested_at,
       em.names AS eastmoney_names, em.as_of AS eastmoney_as_of, em.ingested_at AS eastmoney_ingested_at
FROM universe u CROSS JOIN win
LEFT JOIN stock_listing sl ON sl.ts_code = u.stock_id
LEFT JOIN snc ON snc.ts_code = u.stock_id
LEFT JOIN jy ON jy.code6 = u.code6
LEFT JOIN ths ON ths.code6 = u.code6
LEFT JOIN em ON em.code6 = u.code6
ORDER BY u.stock_id
"""

# Former jyhf CTE body verbatim, run as its own statement and merged
# by code6 in Python (_df07_merge_jyhf).
_DF07_JYHF_SQL = """
    SELECT split_part(stock_id, '.', 1) AS code6, array_agg(DISTINCT stock_name) AS names, max(created_at)::text AS as_of,
           max(greatest(created_at, coalesce(updated_at, created_at))) AT TIME ZONE 'Asia/Shanghai' AS ingested_at
    FROM subject_stock_daily_snapshot
    WHERE trade_date = %s::date AND stock_name <> ''
    GROUP BY split_part(stock_id, '.', 1)
"""
