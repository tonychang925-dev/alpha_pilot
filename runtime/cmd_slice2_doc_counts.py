"""CMD slice-2 registry-document machine counts generator
(round-13 residual S2-04).

Recomputes every number in the MACHINE-COUNTS block of
docs/cmd-slice2-section13-3-registry.md from the live tree and
rewrites the block in place:

- head: `git rev-parse HEAD` of this repository at generation
  time (tests/unit/test_cmd_slice2_doc_counts.py binds the
  block to the current HEAD -- a later code commit turns that
  test red until this script is re-run);
- probe_steps / probe_applied_commands / probe_readback_records:
  the exact constants tests/integration/test_cmd_slice2_db.py
  asserts against the live probe run;
- pytest_collected: a fresh `pytest --collect-only` recount;
- pytest_passed / pytest_skipped / pytest_subtests: a full
  `pytest tests/ -q` run (the probe integration tests skip
  without their environment gate, exactly as in the delivery
  runs);
- unittest_discover_tests: a full `python -m unittest discover`
  run.

Usage: python runtime/cmd_slice2_doc_counts.py
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_DOC = REPO_ROOT / "docs" / "cmd-slice2-section13-3-registry.md"

_BLOCK = re.compile(
    r"<!-- MACHINE-COUNTS-BEGIN\n.*?MACHINE-COUNTS-END -->",
    re.DOTALL)


def _run(argv, timeout=1200):
    out = subprocess.run(
        argv, cwd=REPO_ROOT, capture_output=True, text=True,
        timeout=timeout)
    return out


def _git_head() -> str:
    out = _run(["git", "rev-parse", "HEAD"], timeout=60)
    head = out.stdout.strip()
    if out.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise SystemExit(f"git rev-parse HEAD failed: {out.stderr}")
    return head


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


def _pytest_counts() -> dict:
    collected = _run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q",
         "tests/"], timeout=600)
    match = re.search(r"(\d+) tests collected", collected.stdout)
    if collected.returncode != 0 or match is None:
        raise SystemExit(
            f"pytest --collect-only failed: {collected.stdout[-500:]} "
            f"{collected.stderr[-500:]}")
    counts = {"pytest_collected": int(match.group(1))}
    full = _run([sys.executable, "-m", "pytest", "tests/", "-q"],
                timeout=1200)
    tail = full.stdout[-4000:]
    passed = re.search(r"(\d+) passed", tail)
    skipped = re.search(r"(\d+) skipped", tail)
    subtests = re.search(r"(\d+) subtests passed", tail)
    if passed is None:
        raise SystemExit(
            f"full pytest run produced no summary: {tail}")
    # Bootstrap discipline: the only failures tolerated in this
    # run are the registry-doc count tests themselves, red
    # precisely because the block being regenerated is stale.
    # Their post-generation pass is verified separately in
    # main(); the stamped passed count is the projection
    # (this run's passed + those stale-count failures).
    failed_lines = [line for line in full.stdout.splitlines()
                    if line.startswith("FAILED ")]
    foreign = [line for line in failed_lines
               if "test_cmd_slice2_doc_counts" not in line]
    if foreign:
        raise SystemExit(
            "full pytest run has failures outside the "
            f"registry-doc count tests; refusing to stamp: "
            f"{foreign}")
    counts["pytest_passed"] = int(passed.group(1)) + len(failed_lines)
    counts["pytest_skipped"] = int(skipped.group(1)) if skipped else 0
    counts["pytest_subtests"] = int(subtests.group(1)) if subtests else 0
    return counts


def _unittest_count() -> int:
    out = _run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests",
         "-t", "."], timeout=1200)
    match = re.search(r"Ran (\d+) tests", out.stderr)
    if match is None:
        raise SystemExit(
            f"unittest discover produced no summary: "
            f"{out.stderr[-500:]}")
    if "OK" not in out.stderr:
        # Same bootstrap discipline as the pytest leg: the only
        # tolerated failures are the registry-doc count tests,
        # red because the block being regenerated is stale.
        fail_lines = [line for line in out.stderr.splitlines()
                      if line.startswith(("FAIL:", "ERROR:"))]
        foreign = [line for line in fail_lines
                   if "test_cmd_slice2_doc_counts" not in line]
        if foreign or not fail_lines:
            raise SystemExit(
                "unittest discover has failures outside the "
                f"registry-doc count tests: {fail_lines}")
    return int(match.group(1))


def main() -> int:
    counts = {}
    counts["head"] = _git_head()
    counts["generated_at"] = datetime.now(
        timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    counts.update(_integration_constants())
    counts.update(_pytest_counts())
    counts["unittest_discover_tests"] = _unittest_count()
    order = ["head", "generated_at", "probe_steps",
             "probe_applied_commands", "probe_readback_records",
             "pytest_collected", "pytest_passed", "pytest_skipped",
             "pytest_subtests", "unittest_discover_tests"]
    block = "<!-- MACHINE-COUNTS-BEGIN\n" + "\n".join(
        f"{key}: {counts[key]}" for key in order) + \
        "\nMACHINE-COUNTS-END -->"
    text = REGISTRY_DOC.read_text(encoding="utf-8")
    new_text, n = _BLOCK.subn(block, text)
    if n != 1:
        raise SystemExit(
            f"expected exactly one MACHINE-COUNTS block, found {n}")
    REGISTRY_DOC.write_text(new_text, encoding="utf-8")
    print(block)
    verify = _run(
        [sys.executable, "-m", "pytest",
         "tests/unit/test_cmd_slice2_doc_counts.py", "-q"],
        timeout=600)
    print(verify.stdout[-500:])
    if verify.returncode != 0:
        raise SystemExit(
            "post-generation registry-doc count tests are not "
            f"green: {verify.stdout[-1000:]} {verify.stderr[-500:]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
