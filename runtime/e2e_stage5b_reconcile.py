"""Pinned 2026-12-07 script-chain reconciliation against formal 5b assets.

Read-only: KB blobs by commit+path+bytes+SHA-256, formal assets by pinned
ref.  Semiconductor is filtered first; a semiconductor primary is nulled,
never re-chosen.  Numeric coincidence is never called definitional equality.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Mapping, Sequence

from core.contracts.m12 import (
    AssetCategory, AuthorityClass, OperationChannel, PinnedAssetReadRequest)
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.rs05_stage5b_seed import (
    ISOLATED_SCHEMA, LIVE_MAINLINE_IDS, SEMICONDUCTOR_RECAP_ID)
from runtime.e2e_stage5b_adapters import Stage5bState, obtain_seed, producer_context
from runtime.e2e_stage5b_seed import M12_CONNECT_PARAMS
from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE, STAGE1_SHAPE, bootstrap_m12

KB_REPO = Path("/Users/admin/Documents/ai-theme-knowledge")
COMMIT = "c887d3fb1bb335581c9540e39071cb1ecce1e485"
PREFIX = "project-control/pan-hou-fu-pan/scripts/"
PINS = {
    "strong": ("ch3_m02_u01/runs-2026-12-07/strong-2026-12-07.json", 4618498, "a50492090e2591831a38f813e26444cd8b63735f24cb23f06ba5e4e266ec866b"),
    "independent": ("ch3_m02_u01/runs-2026-12-07/independent-2026-12-07.json", 7930, "4093ad28981a8716dc0ae24f301ea083bc8fe67bda5dccd9312a00de7dc1e131"),
    "pool_state": ("ch3_m02_u02/runs-2026-12-07/pool-state-2026-12-07.json", 204442, "a4cb5372dee63e187cf68a60ca47b7a894271115227f0c1bfd417e85e65ef6ab"),
    "pool_view": ("ch3_m02_u03/runs-2026-12-07/pool-view-2026-12-07.json", 64563, "c923fd9818488f96abc86d5a4684b932f8a98e432f18678320511514a8996c03"),
    "identity_facts": ("ch3_m01_u01/runs-2026-12-07/identity-facts-2026-12-07.json", 2899, "30e381c08fffe78430be052671dd05a2967adaa17b3dcd8af0b357bd997f7f35"),
    "leader_evidence": ("ch3_m01_u02/runs-2026-12-07/leader-evidence-2026-12-07.json", 2543, "c58d9a0cac6e628252f9040bd54082fd515eecec6f1c1510a1db93dbfdd01e06"),
    "rs_facts": ("rs/runs-2026-12-07/rs-facts-2026-12-07.json", 1948810, "36024336ad85921819be31fc94947b5c74873d62675e4a54ba89cb8aea9fbd7c"),
    "mainlines_strong": ("ch3_m02_u01/inputs/mainlines-strong-2026-12-07.json", 2333, "bcf853a54cc407cd9b3f35dfb684bcd445ade9081c12da5ea408b33cb61418a7"),
}
CALIBER_DIFFERENCES = (
    "UNIVERSE_SEMICONDUCTOR_AND_SCOPE_LAYERS", "V17_CONTRACT_AUDIT_PENDING",
    "BARE_CODE_VS_SUFFIX_SSE_M03_NON_SSE_BLOCKED", "LIFECYCLE_RULES_AND_PRIOR_149",
    "LIMIT_UP_DEFINITIONS_NOT_HARMONIZED", "IDENTITY_20261204_SEED_ONLY",
    "REGISTERED_GAPS_EXCLUDED", "FUND_MEMBER_SET_NO_CROSS_LINE_SUM",
    "SCRIPT_PRODUCTION_SEMANTICS_NOT_FORMAL")


class ReconcileBlocked(RuntimeError):
    pass


def read_pinned_script_chain(kb_repo: Path = KB_REPO) -> dict[str, Any]:
    out = {}
    for name, (path, size, digest) in PINS.items():
        data = subprocess.check_output(
            ["git", "-C", str(kb_repo), "cat-file", "-p", f"{COMMIT}:{PREFIX}{path}"])
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ReconcileBlocked(f"script pin mismatch {name}")
        out[name] = json.loads(data)
    return out


def filter_strong(records: Sequence[Mapping[str, Any]], *,
                  scope_by_bare: Mapping[str, Sequence[str]] | None = None):
    """Filter semiconductor first; NO_BAR_DATA may be retained only by Scope."""
    scope_by_bare = scope_by_bare or {}
    kept, excluded = [], []
    for original in records:
        r = dict(original)
        per = dict(r.get("per_mainline") or {})
        lines = sorted(set(per) & set(LIVE_MAINLINE_IDS))
        retained_by_scope = False
        if not lines and SEMICONDUCTOR_RECAP_ID not in per:
            lines = sorted(set(scope_by_bare.get(r["stock_code"], ())) & set(LIVE_MAINLINE_IDS))
            retained_by_scope = bool(lines)
        if not lines:
            excluded.append({**r, "reconcile_lines": [],
                             "attribution_codes": ["SEMICONDUCTOR_ONLY_EXCLUDED"
                                                   if SEMICONDUCTOR_RECAP_ID in per
                                                   else "OUTSIDE_PROVED_LIVE_SCOPE"]})
            continue
        r["per_mainline"] = {k: per[k] for k in lines if k in per}
        r["reconcile_lines"] = lines
        r["original_primary_mainline"] = r.get("primary_mainline")
        codes = []
        if SEMICONDUCTOR_RECAP_ID in per:
            codes.append("SEMICONDUCTOR_PART_REMOVED_FORMAL_PART_KEPT")
        if r.get("primary_mainline") == SEMICONDUCTOR_RECAP_ID:
            r["primary_mainline"] = None
            codes.append("PRIMARY_REDERIVATION_NOT_AUTHORIZED")
        if retained_by_scope:
            codes.append("NO_BAR_DATA_RETAINED_BY_PROVED_SCOPE")
        r["attribution_codes"] = codes
        kept.append(r)
    validate_filtered_strong(kept)
    return kept, excluded


def validate_filtered_strong(records: Sequence[Mapping[str, Any]]) -> None:
    for r in records:
        if SEMICONDUCTOR_RECAP_ID in (r.get("per_mainline") or {}) \
                or SEMICONDUCTOR_RECAP_ID in (r.get("reconcile_lines") or ()) \
                or r.get("primary_mainline") == SEMICONDUCTOR_RECAP_ID:
            raise ReconcileBlocked("N29 strong semiconductor not filtered")
        original = r.get("original_primary_mainline", r.get("primary_mainline"))
        if original == SEMICONDUCTOR_RECAP_ID:
            if r.get("primary_mainline") is not None:
                raise ReconcileBlocked("N29 primary re-chosen")
        elif r.get("primary_mainline") != original:
            raise ReconcileBlocked("N29 primary re-chosen")


def _read(service, asset):
    module = asset["producer_module"]
    context = producer_context("M11", run_id="stage5b-reconcile",
                               correlation_id="stage5b-reconcile")
    result = service.read_pinned_asset(PinnedAssetReadRequest(
        context=context, operation_channel=OperationChannel.READ_PINNED,
        pinned_version_ref=asset["pinned_version_ref"],
        expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
        expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        expected_producer_module=module, expected_artifact_kind=asset["artifact_kind"]))
    if result.payload_view is None:
        raise ReconcileBlocked(f"pinned read failed {asset['pinned_version_ref']} {result.diagnostics}")
    return result.payload_view


def reconcile_formal() -> dict[str, Any]:
    from runtime.e2e_stage5b import database_state
    service = M12Service(bootstrap_m12(schema=ISOLATED_SCHEMA, shape=STAGE1_SHAPE,
                                       pgpassfile=DEFAULT_PGPASSFILE, **M12_CONNECT_PARAMS))
    state = Stage5bState(service=service)
    obtain_seed(state, run_id="stage5b-reconcile", correlation_id="stage5b-reconcile")
    script = read_pinned_script_chain()
    scope_by_bare: dict[str, list[str]] = {}
    suffix_by_bare = {}
    for mid in LIVE_MAINLINE_IDS:
        for sid in state.members(mid):
            scope_by_bare.setdefault(sid[:6], []).append(mid); suffix_by_bare[sid[:6]] = sid
    pool_ids = [r["stock_id"] for r in state.records["ACTIVE_POOL_T_MINUS_1"]]
    for sid in pool_ids:
        suffix_by_bare[sid[:6]] = sid
    kept, excluded = filter_strong(script["strong"]["records"], scope_by_bare=scope_by_bare)
    assets = database_state()["assets"]
    e1 = {}
    e3 = None
    for a in assets:
        if a["producer_module"] == "M11" and a["artifact_kind"] == "E1_MAINLINE_POOL_ADMISSION":
            p = _read(service, a); e1[p.mainline_id] = p
        elif a["producer_module"] == "M11" and a["artifact_kind"] == "E3_POOL_LIFECYCLE_STUDY":
            e3 = _read(service, a)
    items: dict[tuple[str, str], list] = {}
    for mid, p in e1.items():
        for i in p.admission_items:
            items.setdefault((mid, i.qualification_key.stock_id[:6]), []).append(i)
    strong_rows = []
    for r in kept:
        bare = r["stock_code"]; sid = suffix_by_bare.get(bare)
        values = {}
        codes = [*r["attribution_codes"], "V17_CONTRACT_AUDIT_PENDING",
                 "BARE_CODE_VS_SUFFIX_SSE_M03_NON_SSE_BLOCKED"]
        for mid in r["reconcile_lines"]:
            found = items.get((mid, bare), [])
            values[mid] = [{"path_id": i.qualification_key.path_id,
                            "disposition": i.admission_disposition.value,
                            "status": i.item_status.value,
                            "reason_codes": list(i.reason_codes)} for i in found]
            if mid not in e1:
                codes.append("M11_LINE_EARLY_UNKNOWN_NO_ASSET")
            elif not found:
                codes.append("SCRIPT_MEMBER_NOT_IN_PROVED_SCOPE_ITEMS")
        if sid and not sid.endswith(".SH"):
            codes.append("NON_SSE_M03_SOURCE_PERMISSION_BLOCKED")
        strong_rows.append({
            "stock_code": bare, "stock_id_5b": sid,
            "script": {k: r.get(k) for k in ("base_rule_status", "quality_gate_status",
                       "final_eligibility", "routes", "hard_excluded", "per_mainline")},
            "original_primary_mainline": r["original_primary_mainline"],
            "primary_mainline": r["primary_mainline"], "lines": r["reconcile_lines"],
            "stage5b": values, "attribution_codes": sorted(set(codes))})
    e3_by_bare = {i.qualification_key.stock_id[:6]: i for i in e3.lifecycle_items} if e3 else {}
    pool_rows = []
    for r in script["pool_state"]["states"]:
        bare = r["stock_code"]; i = e3_by_bare.get(bare)
        codes = ["LIFECYCLE_RULES_AND_PRIOR_149", "SCRIPT_PRODUCTION_SEMANTICS_NOT_FORMAL"]
        if i is None:
            codes.append("SCRIPT_TODAY_ENTRY_OR_NOT_IN_PRIOR_149")
        elif not i.qualification_key.stock_id.endswith(".SH"):
            codes.append("NON_SSE_M03_SOURCE_PERMISSION_BLOCKED")
        pool_rows.append({
            "stock_code": bare, "stock_id_5b": suffix_by_bare.get(bare),
            "script": {k: r.get(k) for k in ("event_key", "trigger_date", "clock_days_since_strong",
                       "route1_support_break", "route2_fade", "route4_replacement_break",
                       "route5_ma10_break", "big_yang_candidates_agent_review",
                       "current_membership_status")},
            "stage5b": None if i is None else {
                "recommendation": i.lifecycle_recommendation.value,
                "status": i.item_status.value, "reason_codes": list(i.reason_codes),
                "admitted_trade_date": i.admitted_trade_date.isoformat()},
            "attribution_codes": codes})
    independent_rows = [{
        "stock_code": r["stock_code"], "script": r,
        "stage5b": {"m11_e2": "NOT_RUN", "in_prior_149": r["stock_code"] in e3_by_bare},
        "attribution_codes": ["M11_E2_NOT_RUN", "LIMIT_UP_DEFINITIONS_NOT_HARMONIZED"]}
        for r in script["independent"]["records"]]
    rs = script["rs_facts"]
    return {
        "commit": COMMIT, "pins": {k: {"path": PREFIX+v[0], "bytes": v[1], "sha256": v[2]}
                                    for k, v in PINS.items()},
        "caliber_differences": list(CALIBER_DIFFERENCES),
        "script_summaries": {"strong": script["strong"]["summary"],
                             "independent_market": script["independent"]["market"],
                             "independent": script["independent"]["summary"],
                             "pool_open_cycles": script["pool_state"].get("open_cycles"),
                             "pool_exits_written": script["pool_state"].get("exits_written"),
                             "pool_view_in_pool": script["pool_view"].get("in_pool_count"),
                             "rs": rs["summary"]},
        "strong_counts": {"script": len(script["strong"]["records"]), "kept": len(kept),
                          "excluded": len(excluded),
                          "primary_nulled": sum(r["primary_mainline"] is None for r in kept),
                          "e1_asset_lines": sorted(e1)},
        "strong_rows": strong_rows,
        "strong_excluded": [{"stock_code": r["stock_code"],
                             "original_primary_mainline": r.get("primary_mainline"),
                             "attribution_codes": r["attribution_codes"]} for r in excluded],
        "independent_rows": independent_rows, "pool_rows": pool_rows,
        "pool_counts": {"script_states": len(pool_rows), "stage5b_e3": len(e3_by_bare),
                        "script_membership": dict(Counter(r["script"]["current_membership_status"] for r in pool_rows)),
                        "stage5b_recommendations": dict(Counter(i.lifecycle_recommendation.value for i in e3_by_bare.values()))},
        "rs_rows": [{"stock_code": c, "script": rs["by_code"].get(c),
                     "stage5b": "SSE_M03_ASSET" if (suffix_by_bare.get(c) or "").endswith(".SH") else "NON_SSE_NO_M03_ASSET",
                     "attribution_codes": ["RS_EVIDENCE_NOT_QUALIFICATION_GATE",
                                           "BARE_CODE_VS_SUFFIX_SSE_M03_NON_SSE_BLOCKED"]}
                    for c in sorted({r["stock_code"] for r in strong_rows} | set(e3_by_bare))],
        "identity_note": "script identity/leader evidence are side evidence only; 5b uses 2026-12-04 proved seed",
    }


def main() -> int:
    out = reconcile_formal()
    Path(os.environ.get("ALPHAPILOT_STAGE5B_RECONCILE_OUTPUT", "/tmp/stage5b-reconcile.json")).write_text(
        json.dumps(out, ensure_ascii=False, indent=2, default=str))
    print(json.dumps({"strong": out["strong_counts"], "pool": out["pool_counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
