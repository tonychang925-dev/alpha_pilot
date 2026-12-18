"""CMD slice-1 isolated real-database probe entry (schema kept).

Environment gate ``ALPHAPILOT_CMD_SLICE1_PROBE=1``; see
``runtime.cmd_slice1_probe`` for the exact real coverage and the
slice-2 boundary.  No doubles at any layer.
"""

from __future__ import annotations

import os
import unittest


@unittest.skipUnless(os.environ.get("ALPHAPILOT_CMD_SLICE1_PROBE") == "1",
                     "ALPHAPILOT_CMD_SLICE1_PROBE=1 required")
class CmdSlice1DbTest(unittest.TestCase):
    def test_slice1_probe(self):
        from runtime.cmd_slice1_probe import (
            SchemaExistsError, run_probe, verify_preserved_evidence,
        )
        try:
            out = run_probe()
        except SchemaExistsError:
            # The probe refuses to rerun over preserved delivery
            # evidence (pre-review M7); verify that evidence read-only
            # instead of destroying it.
            preserved = verify_preserved_evidence()
            self.assertTrue(preserved["ok"], preserved)
            self.assertGreater(
                preserved["table_counts"]["queue_version_event"], 0)
            return
        self.assertTrue(out["ok"], out)
        labels = [step[0] for step in out["steps"]]
        for required in ("CMD-T21", "CMD-T05a",
                         "CMD-T03/T04-REVOKE_MAINLINE",
                         "CMD-T03/T04-DELIST_MAINLINE",
                         "cas-conflict-requeue",
                         "execution-digest-mismatch", "public-0/0/0",
                         "pool-direct-ruling",
                         "withdrawal-terminal-short-circuit",
                         "establish-gate"):
            self.assertIn(required, labels)


if __name__ == "__main__":
    unittest.main()
