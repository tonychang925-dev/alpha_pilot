"""DF-07 split-statement boundaries: real pure helpers, zero doubles.

The jyhf duplicate fail-closed path cannot be produced by the real
GROUP BY query, so the merge logic is a pure function tested directly
on real row-shaped data; read_df07_limit_facts returns FAILED whenever
it reports a duplicate.  No connection or function is mocked/patched.
Real-database equivalence (four groups, rows + content_hash) is the
separate stage-5b r2 capture, not this unit file.
"""
from datetime import date

from source_adapters.market.m01_postgres import (
    _df07_listing_open_days, _df07_merge_jyhf)

# SSE open days around 2026-12-07 (12-05/12-06 closed weekend shape).
OPEN = [date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3),
        date(2026, 12, 4), date(2026, 12, 7)]
T = date(2026, 12, 7)


def test_list_date_none_stays_none():
    assert _df07_listing_open_days(None, date(2025, 9, 1), T, OPEN) is None


def test_list_date_before_calendar_start_clamped():
    # Window starts at calendar_start, not the earlier list_date.
    assert _df07_listing_open_days(date(1990, 12, 19), date(2026, 12, 3), T, OPEN) == 3


def test_list_date_after_trade_date_is_zero():
    assert _df07_listing_open_days(date(2026, 12, 8), date(2025, 9, 1), T, OPEN) == 0
    # calendar_start alone after T is also 0, never negative.
    assert _df07_listing_open_days(date(2026, 12, 1), date(2026, 12, 8), T, OPEN) == 0


def test_endpoints_open_and_closed():
    # Both endpoints open and inclusive.
    assert _df07_listing_open_days(date(2026, 12, 1), date(2025, 9, 1), T, OPEN) == 5
    assert _df07_listing_open_days(T, date(2025, 9, 1), T, OPEN) == 1
    # Closed start (weekend) counts only the open days after it.
    assert _df07_listing_open_days(date(2026, 12, 5), date(2025, 9, 1), T, OPEN) == 1
    assert _df07_listing_open_days(date(2026, 12, 6), date(2025, 9, 1), T, OPEN) == 1
    # Closed trade_date end: open days up to it only.
    assert _df07_listing_open_days(date(2026, 12, 3), date(2025, 9, 1),
                                   date(2026, 12, 6), OPEN) == 2
    # NULL calendar_start: SQL greatest ignores it.
    assert _df07_listing_open_days(date(2026, 12, 4), None, T, OPEN) == 2


def test_jyhf_absent_is_none_and_present_carried_exactly():
    rows = [{"code6": "600000"}, {"code6": "000001"}]
    jyhf = [{"code6": "600000", "names": ["浦发银行"], "as_of": "a",
             "ingested_at": "i"}]
    assert _df07_merge_jyhf(rows, jyhf) is None
    assert rows[0]["jyhf_names"] == ["浦发银行"]
    assert rows[0]["jyhf_as_of"] == "a" and rows[0]["jyhf_ingested_at"] == "i"
    assert rows[1]["jyhf_names"] is None
    assert rows[1]["jyhf_as_of"] is None and rows[1]["jyhf_ingested_at"] is None


def test_jyhf_duplicate_code6_fail_closed_no_merge():
    rows = [{"code6": "600000"}]
    jyhf = [{"code6": "600000", "names": ["甲"], "as_of": "a", "ingested_at": "i"},
            {"code6": "600000", "names": ["乙"], "as_of": "b", "ingested_at": "j"}]
    assert _df07_merge_jyhf(rows, jyhf) == "600000"
    assert "jyhf_names" not in rows[0]  # first row never silently taken
