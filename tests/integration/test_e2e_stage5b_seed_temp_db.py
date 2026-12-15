"""Stage-5b seed temporary real-database probe entry (schemas kept).

Environment gate ``ALPHAPILOT_STAGE5B_SEED_PROBE=1``; see
``runtime.e2e_stage5b_seed_probe`` for the exact real coverage and the
D10 pre-confirmation boundary.  No doubles at any layer.
"""

from __future__ import annotations

import os
import unittest


@unittest.skipUnless(os.environ.get("ALPHAPILOT_STAGE5B_SEED_PROBE") == "1",
                     "ALPHAPILOT_STAGE5B_SEED_PROBE=1 required")
class Stage5bSeedTempDbTest(unittest.TestCase):
    def test_seed_probe(self):
        from runtime.e2e_stage5b_seed_probe import run_probe
        out = run_probe()
        self.assertTrue(out["ok"], out)
        self.assertEqual(6, len(out["confirmed_digests"]))


if __name__ == "__main__":
    unittest.main()
