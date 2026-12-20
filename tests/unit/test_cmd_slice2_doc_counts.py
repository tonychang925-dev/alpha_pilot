"""CMD slice-2 registry-document machine counts (fix round 13
item 5, S2-04).

The registry document docs/cmd-slice2-section13-3-registry.md
carries a machine-count block.  This test parses that block and
asserts every number in it against an independent machine
recount: the probe counts against the exact constants the
isolated DB integration test asserts against the live run, and
the pytest collection count against a fresh --collect-only
recount.  A number drifting on either side turns this test red;
stale report numbers can no longer pass silently (AP-CMD-S2-04).
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_DOC = REPO_ROOT / "docs" / "cmd-slice2-section13-3-registry.md"

_BLOCK = re.compile(
    r"<!-- MACHINE-COUNTS-BEGIN\n(.*?)MACHINE-COUNTS-END -->",
    re.DOTALL)


def _doc_counts() -> dict:
    text = REGISTRY_DOC.read_text(encoding="utf-8")
    match = _BLOCK.search(text)
    if match is None:
        raise AssertionError(
            "registry document carries no MACHINE-COUNTS block; "
            "the S2-04 machine-count block is missing")
    counts = {}
    for line in match.group(1).splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        counts[key.strip()] = value.strip()
    return counts


def _integration_constants() -> dict:
    spec = importlib.util.spec_from_file_location(
        "cmd_slice2_db_constants",
        REPO_ROOT / "tests" / "integration" / "test_cmd_slice2_db.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {
        "probe_steps": module.EXPECTED_PROBE_STEPS,
        "probe_applied_commands": module.EXPECTED_APPLIED_COMMANDS,
        "probe_readback_records": module.EXPECTED_READBACK_RECORDS,
    }


def _pytest_collected() -> int:
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q",
         "tests/"],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=600)
    if out.returncode != 0:
        raise AssertionError(
            f"pytest --collect-only failed: {out.stdout} "
            f"{out.stderr}")
    match = re.search(r"(\d+) tests collected", out.stdout)
    if match is None:
        raise AssertionError(
            f"cannot parse collection count: {out.stdout[-500:]}")
    return int(match.group(1))


class RegistryDocCountsTest(unittest.TestCase):
    def test_block_carries_head_and_timestamp(self):
        counts = _doc_counts()
        self.assertRegex(counts.get("head", ""), r"^[0-9a-f]{40}$")
        self.assertTrue(counts.get("generated_at"))

    def test_probe_counts_match_integration_constants(self):
        counts = _doc_counts()
        for key, expected in _integration_constants().items():
            self.assertEqual(
                int(counts[key]), expected,
                f"registry document {key}={counts.get(key)} "
                f"!= integration constant {expected}")

    def test_pytest_collected_matches_recount(self):
        counts = _doc_counts()
        self.assertEqual(
            int(counts["pytest_collected"]), _pytest_collected(),
            "registry document pytest_collected is stale against "
            "a fresh --collect-only recount")


if __name__ == "__main__":
    unittest.main()
