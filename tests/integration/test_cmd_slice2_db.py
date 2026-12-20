"""CMD slice-2 isolated real-database probe entry (fresh schema
per run, bound to the current HEAD).

Environment gate ``ALPHAPILOT_CMD_SLICE2_PROBE=1``; see
``runtime.cmd_slice2_probe`` for the exact real coverage.  The
probe always runs the current implementation on a fresh isolated
schema whose name carries the current HEAD short sha and the pid;
the schema is dropped on success and kept on failure for
diagnosis.  No doubles at any layer.
"""

from __future__ import annotations

import os
import subprocess
import time
import unittest
from pathlib import Path

# Slice-2 fix round 13 item 5 (S2-04): exact machine counts for
# the current probe, asserted against the live run below.  The
# registry document's machine-count block is asserted against
# these same constants by tests/unit/test_cmd_slice2_doc_counts.py
# -- a drift on either side turns a test red instead of silently
# going stale in a delivery report (AP-CMD-S2-04).
EXPECTED_PROBE_STEPS = 164
EXPECTED_APPLIED_COMMANDS = 17
EXPECTED_READBACK_RECORDS = 25


def _head_short_sha() -> str:
    # Slice-2 fix round item 15: fail-closed -- a run that cannot
    # bind its evidence schema to the current HEAD must not run at
    # all (the old nogit timestamp fallback silently unbound it).
    out = subprocess.run(
        ["git", "rev-parse", "--short=12", "HEAD"],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True, text=True, timeout=30)
    sha = out.stdout.strip()
    if out.returncode != 0 or not sha:
        raise RuntimeError(
            "git rev-parse HEAD failed; the slice-2 probe evidence "
            "schema cannot be bound to the current HEAD (fail-closed)")
    return sha


@unittest.skipUnless(os.environ.get("ALPHAPILOT_CMD_SLICE2_PROBE") == "1",
                     "ALPHAPILOT_CMD_SLICE2_PROBE=1 required")
class CmdSlice2DbTest(unittest.TestCase):
    def test_slice2_probe(self):
        from runtime.cmd_slice2_probe import run_probe
        from source_adapters.market.cmd_postgres import CmdLedgerStore
        sha = _head_short_sha()
        schema = f"cmd_iso_slice2_it_{sha}_{os.getpid()}"
        run_scope = f"slice2-it-{sha}-{os.getpid()}"
        out = run_probe(schema=schema, run_scope=run_scope)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["schema"], schema)
        labels = [step[0] for step in out["steps"]]
        self.assertEqual(len(labels), EXPECTED_PROBE_STEPS)
        self.assertEqual(len(set(labels)), EXPECTED_PROBE_STEPS)
        self.assertEqual(out["applied_commands"],
                         EXPECTED_APPLIED_COMMANDS)
        self.assertEqual(out["readback_records"],
                         EXPECTED_READBACK_RECORDS)
        for required in ("identity-chain",
                         "initialization-baselines",
                         "slice2-establish-applied",
                         "slice2-appoint-applied",
                         "slice2-admit-applied",
                         "slice2-fade-applied",
                         "slice2-exitpool-fade-blocked",
                         "slice2-exitlive-applied",
                         "slice2-exitpool-applied",
                         "slice2-restart-applied",
                         "slice2-annotate-applied",
                         "slice2-appoint2-applied",
                         "slice2-replace-applied",
                         "slice2-revoke-applied",
                         "slice2-establish3-applied",
                         "slice2-appoint4-applied",
                         "slice2-normalend-applied",
                         "slice2-establish2-applied",
                         "slice2-admit2-applied",
                         "slice2-exitlive-nonfade-applied",
                         "slice2-ub04-zhongjun-blocked",
                         "slice2-ub15-blocked",
                         "slice2-ub09-blocked",
                         "slice2-ub18-held",
                         "slice2-spec-mismatch-refused",
                         "slice2-annotate-duplicate-blocked",
                         "slice2-annotate-duplicate-held",
                         "slice2-exitpool-repeat-blocked",
                         "slice2-catchup-locked-refused",
                         "slice2-ub17-approve-blocked",
                         "slice2-ub17-draft-unburned",
                         "slice2-group-execute-blocked",
                         "slice2-baselines-duplicate-refused",
                         "slice2-baselines-formal-refused",
                         "slice2-baselines-kind-records-refused",
                         "slice2-baselines-coverage-missing-refused",
                         "slice2-baselines-roots-unverified-refused",
                         "slice2-restart-live-exited-pending-blocked",
                         "slice2-rootgrid-blocked-releases",
                         "slice2-restart-void-duplicate-blocked",
                         "slice2-readback-event-tamper-blocked",
                         "slice2-unique-index-null-guard",
                         "slice2-tallies", "public-0/0/0"):
            self.assertIn(required, labels)
        store = CmdLedgerStore(schema=schema)
        with store._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(f'DROP SCHEMA "{schema}" CASCADE')


if __name__ == "__main__":
    unittest.main()
