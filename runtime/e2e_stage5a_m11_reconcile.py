"""Stage-5a M11 three-way read-only reconciliation (appendix IX.2).

v0.4 JSON is a historical sample only.  The v0.5 script is copied with
ch3_base into an isolated directory and only its I/O sinks are patched
(no ledger append, no JSON/MD files, no output directory; the report goes
to stdout); criteria are untouched and the patch diff is emitted.  The
script's own connection is readonly.  AlphaPilot is the real SSE E2 run.
Nothing here writes a database or the original script tree.
"""
from __future__ import annotations

import argparse
import dataclasses
import difflib
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from runtime.e2e_stage5a_m11 import (
    CODE_TABLE_DATE_DISCLOSURE, AP_R18F_RETROACTIVITY_DISCLOSURE,
    code_table_preimage, run_stage5a_m11, stock_set_sha256)

KB = Path("/Users/admin/Documents/ai-theme-knowledge")
SCRIPTS = KB / "project-control/pan-hou-fu-pan/scripts"
V05 = SCRIPTS / "ch3_m02_u01/ch3_m02_u01_independent.py"
BASE = SCRIPTS / "ch3_base/ch3_base.py"
V04 = SCRIPTS / "ch3_m02_u01/runs-2026-12-03/independent-2026-12-03.json"
OLD_LEDGER = SCRIPTS / "ch3_m02_u01/ledger/pool_events.jsonl.bak-20261204-pre"
LOCKED = {
    V05: "a9ace63eb5aedf1f5094a556c8a6602776f58ad8620e2a87fdd4a2f0aac9d5ab",
    BASE: "18ec1ec1872280faf74550d153dea595f2c4416d35d5e302e5d179c540ccf852",
    V04: "c12d889d9d93ebfc5ed210a5dbc088844d48f9d07f2557170f86598611adf5e5",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def patched_script(source: str) -> str:
    """I/O sinks only; every replacement must hit exactly as expected."""
    out = source
    out = out.replace("    out_dir.mkdir(parents=True, exist_ok=True)\n", "", 1)
    start = out.index("    if new_events:\n")
    end = out.index("\n    report = {", start)
    out = out[:start] + "    pass  # dry-run: ledger append sink removed" + out[end:]
    start = out.index('    (out_dir / f"independent-{args.date}.json").write_text(')
    end = out.index("\n    lines = [", start)
    out = (out[:start]
           + '    print("DRYRUN_REPORT=" + json.dumps(report, ensure_ascii=False))'
           + out[end:])
    start = out.index('    (out_dir / f"independent-{args.date}.md").write_text(')
    end = out.index("\n", start)
    out = out[:start] + "    pass  # dry-run: markdown sink removed" + out[end:]
    assert "write_text" not in out and '.open("a"' not in out and "mkdir" not in out
    return out


def dry_run(ledger: Path) -> tuple[dict, str]:
    with tempfile.TemporaryDirectory(prefix="stage5a-m11-v05-") as tmp:
        root = Path(tmp)
        (root / "ch3_base").mkdir(); (root / "ch3_m02_u01").mkdir()
        shutil.copyfile(BASE, root / "ch3_base/ch3_base.py")
        (root / "ch3_base/__init__.py").write_text("", encoding="utf-8")
        original = V05.read_text(encoding="utf-8")
        patched = patched_script(original)
        script = root / "ch3_m02_u01/ch3_m02_u01_independent.py"
        script.write_text(patched, encoding="utf-8")
        diff = "".join(difflib.unified_diff(
            original.splitlines(True), patched.splitlines(True),
            "ch3_m02_u01_independent.py (locked original)",
            "ch3_m02_u01_independent.py (dry-run I/O sinks only)"))
        proc = subprocess.run(
            [sys.executable, str(script), "--date", "2026-12-03",
             "--ledger", str(ledger), "--out-dir", str(root / "never-created")],
            capture_output=True, text=True, check=True)
        assert not (root / "never-created").exists()
        line = next(x for x in proc.stdout.splitlines()
                    if x.startswith("DRYRUN_REPORT="))
        return json.loads(line[len("DRYRUN_REPORT="):]), diff


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    for path, want in LOCKED.items():
        if sha(path) != want:
            raise SystemExit(f"locked source SHA mismatch: {path}")
    before = {str(p): (sha(p), p.stat().st_size) for p in (*LOCKED, OLD_LEDGER)}
    out_listing_before = sorted(x.name for x in V04.parent.iterdir())
    with tempfile.TemporaryDirectory(prefix="stage5a-m11-ledger-") as tmp:
        absent = Path(tmp) / "absent-ledger.jsonl"
        empty_report, diff = dry_run(absent)
        assert not absent.exists()
    old_report, diff_old = dry_run(OLD_LEDGER)
    assert diff == diff_old
    after = {str(p): (sha(p), p.stat().st_size) for p in (*LOCKED, OLD_LEDGER)}
    assert before == after
    assert out_listing_before == sorted(x.name for x in V04.parent.iterdir())

    run = run_stage5a_m11(run_id="stage5a-m11-readonly-20261203")
    a = run.artifact
    v04 = json.loads(V04.read_text(encoding="utf-8"))
    t_rows = {r.stock_id: r for r in run.snapshots[0].rows}
    p_rows = {r.stock_id: r for r in run.snapshots[1].rows}
    script = {r["stock_code"]: r for r in empty_report["records"]}
    per_stock = []
    for fact, item in zip(run.facts, a.observation_items):
        gate = item.observation_qualification_layer.hard_gate_audit
        per_stock.append({
            "stock_id": fact.stock_id,
            "t_df07": t_rows[fact.stock_id].status if fact.stock_id in t_rows else None,
            "t_minus_1_df07": (p_rows[fact.stock_id].status
                               if fact.stock_id in p_rows else None),
            "streak_days": fact.streak_days,
            "unknown_reasons": [d.message for d in fact.diagnostics],
            "board": fact.board.value if fact.board else None,
            "code_table_ref": run.code_table_ref,
            "is_st": fact.is_st, "t_close": fact.unadjusted_close_price,
            "category_gate": gate.category_gate_outcome.value if gate else None,
            "price_gate": gate.price_gate_outcome.value if gate else None,
            "historical_baseline": item.historical_observation_status.value,
            "fact_status": item.two_board_fact_layer.fact_status.value,
            "disposition": item.observation_qualification_layer.observation_disposition.value,
            "reason_codes": list(item.observation_qualification_layer.reason_codes),
            "lu_count_6d": fact.lu_count_6d,
            "lu_window_6d_has_unknown": fact.lu_window_6d_has_unknown,
            "lu_count_7d": fact.lu_count_7d,
            "broken_board": fact.broken_board_status.value if fact.broken_board_status else None,
            "theme_attribution": item.observation_qualification_layer.original_theme_attribution_ref,
            "c_gate_applied": item.observation_qualification_layer.c_gate_applied,
            "script_v05_absent_ledger": script.get(fact.stock_id[:6]),
        })
    ap_met = {x["stock_id"] for x in per_stock if x["fact_status"] == "TWO_BOARD_FACT_MET"}
    script_sse = {c + ".SH" for c in script if c + ".SH" in set(run.sse)}
    differences = [
        {"item": "SZSE/BSE script triggered outside SSE scope",
         "classification": "事前口径差",
         "stocks": sorted(c for c in script if c + ".SH" not in set(run.sse)),
         "note": "SZSE_BLOCKED_NOT_EVALUATED / BSE_NOT_EVALUATED; disclosed by count+hash"},
        {"item": "SSE triggered set", "classification": "无差异" if ap_met == script_sse else "未核",
         "alphapilot": sorted(ap_met), "script_v05": sorted(script_sse),
         "only_alphapilot": sorted(ap_met - script_sse),
         "only_script": sorted(script_sse - ap_met)},
        {"item": "AP-R18(f) retroactivity (B)", "classification": "事前口径差",
         "note": AP_R18F_RETROACTIVITY_DISCLOSURE,
         "affected": sorted(x["stock_id"] for x in per_stock
                            if x["disposition"] == "EXCLUDED_BY_GATE")},
        {"item": "legal-empty vs old ledger already", "classification": "事前口径差",
         "alphapilot_already": a.summary_counts.already_in_observation_pool_count,
         "script_absent_ledger": empty_report["summary"],
         "script_old_ledger_bak_20261204_pre": old_report["summary"],
         "v04_already": v04["summary"]["already_in_pool"]},
        {"item": "688 reason literal", "classification": "事前口径差",
         "note": "script CATEGORY_GATE_STAR_688 vs contract CATEGORY_GATE_688"},
        {"item": "87/88/91 anchors", "classification": "事前口径差",
         "note": ("v0.4 B1 limit_up_total=91 is the old script caliber; "
                  "integration-contract 87/88/91 are unresolved separate "
                  "anchors, none used as a criterion or picked to match. "
                  "This run reports its own SSE-table T LIMIT_UP count."),
         "v04_limit_up_total_b1": v04["market"]["limit_up_total_b1"],
         "v05_limit_up_total_b1": empty_report["market"]["limit_up_total_b1"],
         "alphapilot_sse_t_limit_up": sum(
             1 for r in run.snapshots[0].rows
             if r.stock_id.endswith(".SH") and r.status == "LIMIT_UP"),
         "alphapilot_all_rows_t_limit_up_with_sse_table": sum(
             1 for r in run.snapshots[0].rows if r.status == "LIMIT_UP")},
        {"item": "other pre-registered calibers", "classification": "事前口径差",
         "note": ("else=MAIN vs closed table UNKNOWN; missing bar break vs "
                  "UNKNOWN; silent gate pass vs GATE_EVIDENCE_UNKNOWN; "
                  "gate-before-already vs history short-circuit; daily-line "
                  "days vs SSE calendar; ST source/cutoff; duplicate rows; "
                  "run_has_unknown_before/15d vs exact streak")},
    ]
    s = a.summary_counts
    equations = {
        "universe": s.universe_stock_count == (
            s.newly_qualified_count + s.already_in_observation_pool_count
            + s.excluded_by_gate_count + s.gate_evidence_unknown_count
            + s.fact_not_met_count + s.fact_unknown_count
            + s.blocked_count + s.failed_count),
        "triggered": s.triggered_two_board_count == (
            s.newly_qualified_count + s.already_in_observation_pool_count
            + s.excluded_by_gate_count + s.gate_evidence_unknown_count
            + s.gate_blocked_count + s.gate_failed_count),
    }
    report = {
        "trade_date": "2026-12-03", "read_semantics": "CURRENT_READ",
        "code_table_ref": run.code_table_ref,
        "code_table_jcs_preimage": code_table_preimage(),
        "code_table_date_disclosure": CODE_TABLE_DATE_DISCLOSURE,
        "ap_r18f_disclosure": AP_R18F_RETROACTIVITY_DISCLOSURE,
        "snapshots": [{"trade_date": x.trade_date.isoformat(), "status": x.status,
                       "content_hash": x.content_hash, "rows": len(x.rows),
                       "calendar_basis": x.calendar_basis} for x in run.snapshots],
        "universe": {"sse": len(run.sse), "szse_excluded": len(run.szse),
                     "bse_excluded": len(run.bse),
                     "sse_set_sha256": stock_set_sha256(run.sse),
                     "szse_excluded_set_sha256": stock_set_sha256(run.szse),
                     "bse_excluded_set_sha256": stock_set_sha256(run.bse),
                     "universe_scope_ref": a.universe_scope_ref,
                     "scope_jcs_preimage": run.scope_preimage},
        "summary": dataclasses.asdict(s), "equations": equations,
        "artifact": {"status": a.artifact_status.value,
                     "digest_publish_eligibility": a.digest_publish_eligibility.value,
                     "publish_eligibility": a.publish_eligibility.value,
                     "study_version": a.study_version,
                     "content_digest": a.content_digest,
                     "diagnostics": [dataclasses.asdict(d) for d in a.diagnostics]},
        "save_binding": run.save_binding(),
        "v04_historical": {"rule_version": v04["rule_version"],
                           "market": v04["market"], "summary": v04["summary"],
                           "records": v04["records"]},
        "v05_absent_ledger": empty_report,
        "v05_old_ledger": {"input": str(OLD_LEDGER), "report": old_report},
        "source_integrity": {"before": before, "after": after,
                             "output_dir_listing_unchanged": True},
        "differences": differences, "per_stock_sse": per_stock,
    }
    out = Path(args.out_dir); out.mkdir(parents=True, exist_ok=True)
    (out / "stage5a-m11-reconciliation-20261214.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8")
    (out / "stage5a-m11-v05-dryrun-io-sink.diff").write_text(diff, encoding="utf-8")
    print(json.dumps({"summary": dataclasses.asdict(s), "equations": equations,
                      "v05_absent": empty_report["summary"],
                      "v05_market": empty_report["market"],
                      "v05_old": old_report["summary"],
                      "v05_records": [(r["stock_code"], r["boards_on_trigger"],
                                       r["admission_action"],
                                       r.get("exclusion_reasons"))
                                      for r in empty_report["records"]],
                      "differences": differences[:2]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
