"""CMD slice-1 isolated real-database probe entry (fresh schema
per run, bound to the current HEAD).

Environment gate ``ALPHAPILOT_CMD_SLICE1_PROBE=1``; see
``runtime.cmd_slice1_probe`` for the exact real coverage and the
slice-2 boundary.  No doubles at any layer.

Round-11 Major 2 (Codex audit round 1, PR #21 comment 7858920024):
this test ALWAYS runs the current implementation for real, on a
fresh isolated schema whose name carries the current HEAD short
sha and the pid, so its evidence is produced by the code under
test at run time.  The pre-round-11 body caught SchemaExistsError
from the probe's preserved delivery schema and passed on
verify_preserved_evidence() alone -- stale evidence left by an
old commit masquerading as a pass for the current HEAD.  That
success path is deleted: verify_preserved_evidence() remains in
the probe module as an auxiliary read-only check of preserved
delivery evidence and is never this test's success criterion.
The fresh schema is dropped on success; on failure it is kept
for diagnosis, and the next run uses a fresh name regardless.
"""

from __future__ import annotations

import os
import subprocess
import time
import unittest
from pathlib import Path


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
            "git rev-parse HEAD failed; the slice-1 probe evidence "
            "schema cannot be bound to the current HEAD (fail-closed)")
    return sha


@unittest.skipUnless(os.environ.get("ALPHAPILOT_CMD_SLICE1_PROBE") == "1",
                     "ALPHAPILOT_CMD_SLICE1_PROBE=1 required")
class CmdSlice1DbTest(unittest.TestCase):
    def test_slice1_probe(self):
        from runtime.cmd_slice1_probe import run_probe
        from source_adapters.market.cmd_postgres import CmdLedgerStore
        sha = _head_short_sha()
        schema = f"cmd_iso_slice1_it_{sha}_{os.getpid()}"
        run_scope = f"slice1-it-{sha}-{os.getpid()}"
        out = run_probe(schema=schema, run_scope=run_scope)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["schema"], schema)
        labels = [step[0] for step in out["steps"]]
        for required in ("CMD-T21", "CMD-T05a",
                         "CMD-T03/T04-REVOKE_MAINLINE",
                         "CMD-T03/T04-DELIST_MAINLINE",
                         "cas-conflict-requeue",
                         "execution-digest-mismatch", "public-0/0/0",
                         "pool-direct-ruling",
                         "withdrawal-terminal-short-circuit",
                         "establish-gate",
                         "r11a-dependency-missing-finalised",
                         "r11f-dependency-applied-passes-gate"):
            self.assertIn(required, labels)
        # Success only: drop the per-run schemas (the run's own
        # schema and its derived legacy scratch) so repeated runs
        # do not accumulate; a failed run keeps both for diagnosis
        # (assertions above raise first).
        store = CmdLedgerStore(schema=schema)
        with store._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(f'DROP SCHEMA "{schema}" CASCADE')
                cursor.execute(
                    f'DROP SCHEMA "{out["legacy_schema"]}" CASCADE')


if __name__ == "__main__":
    unittest.main()
