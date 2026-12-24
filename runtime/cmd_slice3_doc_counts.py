"""Generate the MACHINE-COUNTS block of
docs/cmd-slice3-identity-registry.md from real recounts.

Mirrors the slice-2 mechanism (runtime/cmd_slice2_doc_counts.py):
the block is produced by actually running the counts -- git HEAD,
pytest --collect-only over tests/, a full pytest run of the CMD
test files, and the slice-3 probe constants imported from the
integration test -- never by hand.  tests/unit/
test_cmd_slice3_doc_counts.py asserts the block against independent
recounts, so a stale block turns the suite red.

Usage: python -m runtime.cmd_slice3_doc_counts [--write]
Without --write the block is printed to stdout.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_DOC = REPO_ROOT / "docs" / "cmd-slice3-identity-registry.md"

_BLOCK = re.compile(
    r"<!-- MACHINE-COUNTS-BEGIN\n.*?MACHINE-COUNTS-END -->",
    re.DOTALL)

# The generator's own test run covers the gated live integration
# test only: the doc-counts test validates the block this generator
# writes, so including it here would be circular.  It is verified
# green in the post-write full-suite run instead.
CMD_TEST_FILES = (
    "tests/integration/test_cmd_slice3_identity_db.py",
)


def _git_head() -> str:
    out = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
        capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"git rev-parse failed: {out.stderr}")
    return out.stdout.strip()


def _pytest_collected() -> int:
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q",
         "tests/"],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=900)
    if out.returncode != 0:
        raise RuntimeError(
            f"pytest --collect-only failed: {out.stdout} {out.stderr}")
    match = re.search(r"(\d+) tests collected", out.stdout)
    if match is None:
        raise RuntimeError(
            f"cannot parse collection count: {out.stdout[-500:]}")
    return int(match.group(1))


def _probe_constants() -> dict:
    sys.path.insert(0, str(REPO_ROOT))
    from tests.integration import test_cmd_slice3_identity_db as t
    return {
        "probe_steps": t.EXPECTED_PROBE_STEPS,
        "probe_registrations": t.EXPECTED_REGISTRATIONS,
    }


def _cmd_tests_run() -> dict:
    env = dict(os.environ)
    env["ALPHAPILOT_CMD_SLICE3_PROBE"] = "1"
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *CMD_TEST_FILES],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=1800,
        env=env)
    tail = out.stdout.strip().splitlines()[-1] if out.stdout.strip() \
        else ""
    passed = re.search(r"(\d+) passed", tail)
    skipped = re.search(r"(\d+) skipped", tail)
    failed = re.search(r"(\d+) failed", tail)
    return {
        "cmd_tests_passed": int(passed.group(1)) if passed else 0,
        "cmd_tests_skipped": int(skipped.group(1)) if skipped else 0,
        "cmd_tests_failed": int(failed.group(1)) if failed else 0,
    }


def build_block() -> str:
    counts = {}
    counts["head"] = _git_head()
    counts["generated_at"] = datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    counts["pytest_collected"] = _pytest_collected()
    counts.update(_probe_constants())
    counts.update(_cmd_tests_run())
    lines = ["<!-- MACHINE-COUNTS-BEGIN"]
    for key in ("head", "generated_at", "pytest_collected",
                "probe_steps", "probe_registrations",
                "cmd_tests_passed", "cmd_tests_skipped",
                "cmd_tests_failed"):
        lines.append(f"{key}: {counts[key]}")
    lines.append("MACHINE-COUNTS-END -->")
    return "\n".join(lines)


def main() -> int:
    block = build_block()
    if "--write" in sys.argv:
        text = REGISTRY_DOC.read_text(encoding="utf-8")
        if _BLOCK.search(text) is None:
            raise RuntimeError("registry doc carries no MACHINE-COUNTS "
                               "block to replace")
        REGISTRY_DOC.write_text(
            _BLOCK.sub(block, text, count=1), encoding="utf-8")
        print(f"wrote machine-count block into {REGISTRY_DOC}")
    else:
        print(block)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
