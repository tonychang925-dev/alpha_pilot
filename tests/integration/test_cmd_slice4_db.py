"""CMD slice-4 live integration test: acceptance binding
(segments 1-4: controlled-entry service layer -- PERM-38b, ENV-18,
CMD-A10, CMD-A13, AC-06 post-commit readback consumption leg, and
segment-4 acceptance-binding execution preparation for A04/A11/A12)
against the real 5434 drill cluster and SELECT-only 5432 ATA source.

Gated by ALPHAPILOT_CMD_SLICE4_PROBE=1 (mirrors the slice-3 probe
gate): without the gate the test skips, because it deploys real
database roles and a real isolated database.  With the gate it
runs the full slice-4 probe (runtime/cmd_slice4_probe.py) against
a fresh HEAD-bound isolated database through the exact code path
the delivery run uses, and asserts the probe's step constants and
the alphapilot_m12 public terminal-zero evidence.  No doubles
anywhere: real login roles, real RLS policies, real session
authentication.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from runtime import cmd_slice4_probe as probe  # noqa: E402
from source_adapters.market import cmd_identity_postgres as identity  # noqa: E402

EXPECTED_PROBE_STEPS = probe.EXPECTED_PROBE_STEPS
EXPECTED_REGISTRATIONS = len(identity.PRINCIPALS) + 1


def _head_short() -> str:
    out = subprocess.run(
        ["git", "rev-parse", "--short=12", "HEAD"], cwd=REPO_ROOT,
        capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise AssertionError(f"git rev-parse failed: {out.stderr}")
    return out.stdout.strip()


@unittest.skipUnless(
    os.environ.get("ALPHAPILOT_CMD_SLICE4_PROBE") == "1",
    "live 5434 probe gate ALPHAPILOT_CMD_SLICE4_PROBE=1 not set")
class CmdSlice4ControlledEntryDbTest(unittest.TestCase):

    def test_controlled_entry_probe(self):
        head = _head_short()
        dbname = f"alphapilot_cmd_iso_s4t{head}"
        run_scope = f"cmd-slice4-test-{head}"
        result = probe.run_probe(dbname, run_scope)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["steps"]), EXPECTED_PROBE_STEPS)
        self.assertTrue(all(s["ok"] for s in result["steps"]))
        self.assertEqual(result["registrations"],
                         EXPECTED_REGISTRATIONS)
        self.assertTrue(
            all(v == 0 for v in result["public"].values()))


if __name__ == "__main__":
    unittest.main()
