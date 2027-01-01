"""CMD slice-3 batch-1 live integration test: isolated identity
trust root against the real 5434 drill cluster.

Gated by ALPHAPILOT_CMD_SLICE3_PROBE=1 (mirrors the slice-2 probe
gate): without the gate the test skips, because it deploys real
database roles and a real isolated database.  With the gate it runs
the full batch-1 probe (runtime/cmd_slice3_probe.py) against a
fresh HEAD-bound isolated database through the exact code path the
delivery run uses, and asserts the probe's step constants and the
alphapilot_m12 public 0/0/0 evidence.  No doubles anywhere: real
login roles, real RLS policies, real digest recomputation.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from runtime import cmd_slice3_probe as probe  # noqa: E402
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
    os.environ.get("ALPHAPILOT_CMD_SLICE3_PROBE") == "1",
    "live 5434 probe gate ALPHAPILOT_CMD_SLICE3_PROBE=1 not set")
class CmdSlice3IdentityDbTest(unittest.TestCase):

    def test_identity_trust_root_probe(self):
        head = _head_short()
        dbname = f"alphapilot_cmd_iso_t{head}"
        run_scope = f"cmd-slice3-test-{head}"
        result = probe.run_probe(dbname, run_scope)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["steps"]), EXPECTED_PROBE_STEPS)
        self.assertTrue(all(s["ok"] for s in result["steps"]))
        self.assertEqual(result["registrations"],
                         EXPECTED_REGISTRATIONS)
        from runtime.formal_db_invariants import FORMAL_DB_BASELINE_20261228
        self.assertEqual(
            result["public"]["m12_assets"],
            FORMAL_DB_BASELINE_20261228.public_m12_assets,
        )
        self.assertEqual(
            result["public"]["m12_audit_records"],
            FORMAL_DB_BASELINE_20261228.public_m12_audit_records,
        )
        self.assertEqual(
            result["public"]["m12_formal_history_snapshots"],
            FORMAL_DB_BASELINE_20261228.public_m12_formal_history_snapshots,
        )
        self.assertEqual(
            result["public"]["identity_tables_in_public"], 0)


if __name__ == "__main__":
    unittest.main()
