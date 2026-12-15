"""Stage-5b M03 4-day chunk equivalence (5432 SELECT-only, zero writes).

Gated by STAGE5B_M03_CHUNK_REAL_DB=1.  The real M01 adapter reads the
same closed stage-5b window slice twice: once through the production
``_chunked`` helper and once as a single read.  No test double at any
layer; rows must match exactly, in order, as must every
``CONFLICT_DUPLICATE_KEY`` diagnostic.
"""

from __future__ import annotations

from datetime import date
import inspect
import os
import unittest

from core.contracts.m01 import Scope
from runtime.e2e_stage5a_m03 import STAGE5B_M03_PURPOSE, _chunked
from runtime.e2e_stage5b_supply import stage5b_m01
from source_adapters.market.m01_postgres import STAGE5A_M03_DAILY_SOURCES

REAL = os.environ.get("STAGE5B_M03_CHUNK_REAL_DB") == "1"
START = date(2026, 11, 30)
END = date(2026, 12, 7)


@unittest.skipUnless(REAL, "STAGE5B_M03_CHUNK_REAL_DB=1 required")
class Stage5bM03ChunkRealDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m01 = stage5b_m01()

    def assert_equivalent(self, read, **extra):
        chunked = _chunked(read, START, END,
                           purpose=STAGE5B_M03_PURPOSE, **extra)
        single = read(start_date=START, end_date=END, scope=Scope.all(),
                      purpose=STAGE5B_M03_PURPOSE, **extra)
        self.assertNotIn(chunked.quality, ("FAILED", "BLOCKED"),
                         chunked.diagnostics[:3])
        self.assertNotIn(single.quality, ("FAILED", "BLOCKED"),
                         single.diagnostics[:3])
        self.assertTrue(single.rows)
        self.assertEqual(chunked.rows, single.rows)
        self.assertEqual(
            chunked.diagnostics,
            tuple(d for d in single.diagnostics
                  if d.code == "CONFLICT_DUPLICATE_KEY"))

    def test_chunk_width_is_four_calendar_days(self):
        source = inspect.getsource(_chunked)
        self.assertIn("timedelta(days=3)", source)
        self.assertNotIn("timedelta(days=13)", source)

    def test_daily_four_day_chunks_equal_single_read(self):
        self.assert_equivalent(
            self.m01.read_equity_daily,
            daily_sources=STAGE5A_M03_DAILY_SOURCES)

    def test_factor_four_day_chunks_equal_single_read(self):
        self.assert_equivalent(self.m01.read_adjustment_factor)


if __name__ == "__main__":
    unittest.main()
