"""Daily production entrypoint for AlphaPilot post-market recap HTML.

Consumes M14 result sets (assembled via ``runtime.e2e_stage4.run_stage4`` or
referenced explicitly via ``--cw-ref``), renders the client-facing visual HTML
artifact, runs the redaction/result-only audit gate, and verifies formal DB
invariants remain completely untouched (zero formal DB writes, zero WR writes
under ``--no-persist-wr``).
"""

from __future__ import annotations

import argparse
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

from apps.postmarket_recap.consumer import load_view_model_from_m14
from apps.postmarket_recap.renderer import render_client_recap_html
from apps.postmarket_recap.rulings import DEFAULT_MAINLINE_RULINGS_PATH
from engines.support_engine.m12_collaboration import M12Service
from runtime.e2e_stage1 import M12_CONNECT_PARAMS
from runtime.e2e_stage4 import CUTOFF_AT, TRADE_DATE, run_stage4
from runtime.e2e_stage4_adapters import (
    FORMAL_SCHEMA,
    PURPOSE,
    Stage4Blocked,
    check_side_effects,
    load_daily_manifest_document,
    side_effect_snapshot,
)
from source_adapters.market.m12_postgres import (
    DEFAULT_PGPASSFILE,
    STAGE1_SHAPE,
    bootstrap_m12,
)


def run_postmarket_recap(
    *,
    run_id: str,
    output_html: Path,
    output_meta: Path,
    stage4_output: Path | None = None,
    daily_manifest_path: Path | None = None,
    expected_manifest_sha256: str | None = None,
    cw_ref: str | None = None,
    correlation_id: str | None = None,
    pgpassfile: str | None = DEFAULT_PGPASSFILE,
    top_n_themes: int = 15,
    extra_redaction_terms: Sequence[str] = (),
    mainline_rulings_path: Path = DEFAULT_MAINLINE_RULINGS_PATH,
) -> dict[str, Any]:
    """Run M14 assembly (or consume explicit cw_ref) and render client visual HTML.

    Never writes to WR (``persist_to_wr=False``), never writes to formal DB
    ``alphapilot_m12``, never publishes.
    """
    if not run_id.strip():
        raise Stage4Blocked("run_id must be non-empty")
    correlation_id = correlation_id or run_id

    index_kline_path: Path | None = None
    theme_fund_snapshot_path: Path | None = None
    theme_fund_snapshot_sha256: str | None = None
    connect_params = dict(M12_CONNECT_PARAMS)
    if daily_manifest_path is not None:
        manifest_doc, _m_bytes, manifest_sha = load_daily_manifest_document(
            daily_manifest_path,
            expected_manifest_sha256=expected_manifest_sha256,
        )
        trade_date = date.fromisoformat(manifest_doc["trade_date"])
        cutoff_at = datetime.fromisoformat(manifest_doc["cutoff_at"])
        schema = manifest_doc["schema"]
        purpose = manifest_doc["purpose"]
        connect_params["dbname"] = manifest_doc["dbname"]
        kline_rel = manifest_doc.get("index_kline_series_artifact")
        if isinstance(kline_rel, str) and kline_rel.strip():
            candidate_kline = daily_manifest_path.parent / kline_rel
            if candidate_kline.is_file():
                index_kline_path = candidate_kline

        # Fail-closed on legacy daily manifests missing theme-fund-snapshot artifact
        # so customer recap never silently mixes or reverts to M07 narrowed scopes.
        theme_fund_rel = manifest_doc.get("theme_fund_snapshot_artifact")
        if not isinstance(theme_fund_rel, str) or not theme_fund_rel.strip():
            raise Stage4Blocked(
                "daily manifest missing required 'theme_fund_snapshot_artifact' "
                "(fail-closed: regenerate daily manifest via runtime.recap_daily_supply "
                "so customer recap uses full-member snapshot scope without silent scope drift)"
            )
        artifacts_map = manifest_doc.get("artifacts")
        tf_entry = artifacts_map.get(theme_fund_rel) if isinstance(artifacts_map, Mapping) else None
        if not isinstance(tf_entry, Mapping) or not isinstance(tf_entry.get("sha256"), str):
            raise Stage4Blocked(
                f"daily manifest missing pinned artifacts SHA-256 entry for {theme_fund_rel!r}"
            )
        theme_fund_snapshot_sha256 = tf_entry["sha256"]
        rel_or_abs = Path(tf_entry.get("path", theme_fund_rel))
        theme_fund_snapshot_path = (
            rel_or_abs if rel_or_abs.is_absolute() else (daily_manifest_path.parent / rel_or_abs)
        )
        if not theme_fund_snapshot_path.is_file():
            raise Stage4Blocked(
                f"pinned theme fund snapshot artifact missing: {theme_fund_snapshot_path}"
            )
    else:
        manifest_sha = None
        trade_date = TRADE_DATE
        cutoff_at = CUTOFF_AT
        schema = FORMAL_SCHEMA
        purpose = PURPOSE

    stage4_doc: dict[str, Any] | None = None
    if cw_ref is None:
        s4_path = stage4_output or output_meta.with_name(output_meta.stem + "-stage4.json")
        stage4_doc = run_stage4(
            run_id=run_id,
            correlation_id=correlation_id,
            output_path=s4_path,
            schema=schema,
            trade_date=trade_date,
            cutoff_at=cutoff_at,
            persist_to_wr=False,
            pgpassfile=pgpassfile,
            daily_manifest_path=daily_manifest_path,
            expected_manifest_sha256=expected_manifest_sha256,
            purpose=purpose,
            connect_params=connect_params,
        )
        cw_saved = (stage4_doc.get("m14") or {}).get("cw_save_status") == "SAVED"
        cw_ref = (stage4_doc.get("cw") or {}).get("ref")
        if not cw_saved or not cw_ref:
            raise Stage4Blocked(
                f"Stage-4 M14 CW did not save: status={stage4_doc.get('status')} "
                f"failures={stage4_doc.get('failures')}"
            )

    repository = bootstrap_m12(
        schema=schema, shape=STAGE1_SHAPE, pgpassfile=pgpassfile, **connect_params
    )
    service = M12Service(repository)
    render_before = side_effect_snapshot(repository, pgpassfile=pgpassfile)

    vm, provenance = load_view_model_from_m14(
        service,
        cw_ref=cw_ref,
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        correlation_id=correlation_id,
        purpose=purpose,
        index_kline_series_path=index_kline_path,
        theme_fund_snapshot_path=theme_fund_snapshot_path,
        expected_theme_fund_snapshot_sha256=theme_fund_snapshot_sha256,
        mainline_rulings_path=mainline_rulings_path,
    )
    rendered = render_client_recap_html(
        vm,
        top_n_themes=top_n_themes,
        extra_redaction_terms=extra_redaction_terms,
    )
    provenance["display_redacted_themes"] = list(rendered.redacted_theme_labels)

    render_after = side_effect_snapshot(repository, pgpassfile=pgpassfile)
    render_side_effects = check_side_effects(
        render_before,
        render_after,
        schema=schema,
        expected_new_assets=0,
        forbid_wr_writes=True,
    )

    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_bytes(rendered.html_bytes)

    meta: dict[str, Any] = {
        "app": "apps.postmarket_recap",
        "run_id": run_id,
        "correlation_id": correlation_id,
        "trade_date": trade_date.isoformat(),
        "cutoff_at": cutoff_at.isoformat(),
        "dbname": connect_params["dbname"],
        "schema": schema,
        "purpose": purpose,
        "daily_manifest_path": str(daily_manifest_path) if daily_manifest_path else None,
        "daily_manifest_sha256": manifest_sha,
        "preview_only": True,
        "wr_persisted": False,
        "published": False,
        "provenance": provenance,
        "html_path": str(output_html),
        "html_bytes": len(rendered.html_bytes),
        "html_sha256": rendered.html_sha256,
        "redaction_audit": {
            "passed": rendered.audit.passed,
            "svg_chart_count": rendered.audit.svg_chart_count,
            "external_ref_detected": rendered.audit.external_ref_detected,
            "violations": list(rendered.audit.violations),
        },
        "render_side_effects": render_side_effects,
        "stage4_side_effects": stage4_doc.get("side_effects") if stage4_doc else None,
        "stage4_m14_summary": stage4_doc.get("m14") if stage4_doc else None,
        "stage4_m13_internal_summary": stage4_doc.get("m13") if stage4_doc else None,
        "metrics_summary": {
            "indices": [
                {
                    "index_code": idx.index_code,
                    "display_name": idx.display_name,
                    "has_t_day": idx.has_t_day,
                    "close": str(idx.close) if idx.close is not None else None,
                    "pct_chg_pct": str(idx.pct_chg_pct) if idx.pct_chg_pct is not None else None,
                    "ma5": str(idx.ma5) if idx.ma5 is not None else None,
                    "ma10": str(idx.ma10) if idx.ma10 is not None else None,
                    "ma20": str(idx.ma20) if idx.ma20 is not None else None,
                }
                for idx in vm.indices
            ],
            "breadth": {
                "advance_count": vm.breadth.advance_count,
                "decline_count": vm.breadth.decline_count,
                "flat_count": vm.breadth.flat_count,
                "known_count": vm.breadth.known_count,
                "advance_ratio_pct": str(vm.breadth.advance_ratio_pct),
                "big_loss_count": vm.breadth.big_loss_count,
            },
            "capital": {
                "tushare_large_net_total_yuan": (
                    str(vm.capital.tushare_large_net_total_yuan)
                    if vm.capital.tushare_large_net_total_yuan is not None
                    else None
                ),
                "tushare_large_net_yi": (
                    str(vm.capital.tushare_large_net_yi)
                    if vm.capital.tushare_large_net_yi is not None
                    else None
                ),
                "valid_stock_count": vm.capital.valid_stock_count,
            },
            "candidate_count": vm.candidate_overview.candidate_root_count,
            "evaluated_count": vm.candidate_overview.evaluated_root_count,
            "theme_fund_scope": vm.theme_fund_scope,
            "theme_fund_ranking_universe": vm.theme_fund_ranking_universe,
            "theme_fund_subject_count": vm.theme_fund_subject_count,
            "theme_fund_snapshot_total_subject_count": vm.theme_fund_snapshot_total_subject_count,
            "top_themes_by_capital": [
                {
                    "subject_key": t.root_code,
                    "theme_name": t.theme_name,
                    "member_count": t.member_count,
                    "tushare_large_net_yi": (
                        str(t.tushare_large_net_yi)
                        if t.tushare_large_net_yi is not None
                        else None
                    ),
                    "mean_pct_chg": (
                        str(t.mean_pct_chg) if t.mean_pct_chg is not None else None
                    ),
                    "limit_up_count": t.limit_up_count,
                }
                for t in vm.themes_by_capital[:top_n_themes]
            ],
            "top_themes_by_return": [
                {
                    "subject_key": t.root_code,
                    "theme_name": t.theme_name,
                    "member_count": t.member_count,
                    "adv_ratio_pct": (
                        str(t.adv_ratio_pct) if t.adv_ratio_pct is not None else None
                    ),
                    "mean_pct_chg": (
                        str(t.mean_pct_chg) if t.mean_pct_chg is not None else None
                    ),
                }
                for t in vm.themes_by_return[:top_n_themes]
            ],
            "live_mainlines": [ml.mainline_name for ml in vm.live_mainlines],
            "live_mainlines_detail": [
                {
                    "root_code": ml.root_code,
                    "mainline_name": ml.mainline_name,
                    "valid_from": ml.valid_from,
                    "tushare_large_net_yi": (
                        str(ml.tushare_large_net_yi)
                        if ml.tushare_large_net_yi is not None
                        else None
                    ),
                    "adv_ratio_pct": (
                        str(ml.adv_ratio_pct) if ml.adv_ratio_pct is not None else None
                    ),
                    "mean_pct_chg": (
                        str(ml.mean_pct_chg) if ml.mean_pct_chg is not None else None
                    ),
                }
                for ml in vm.live_mainlines
            ],
            "active_mainline_ruling": (
                {
                    "ruling_id": vm.active_mainline_ruling.ruling_id,
                    "effective_date": vm.active_mainline_ruling.effective_date.isoformat(),
                    "source": vm.active_mainline_ruling.source,
                    "ruling_text": vm.active_mainline_ruling.ruling_text,
                    "active_mainlines": [
                        {
                            "mainline_name": am.mainline_name,
                            "status": am.status,
                            "anchors": [
                                {"name": a.name, "stock_code": a.stock_code}
                                for a in am.anchors
                            ],
                        }
                        for am in vm.active_mainline_ruling.active_mainlines
                    ],
                    "other_mainlines_state": vm.active_mainline_ruling.other_mainlines_state,
                    "other_mainlines_statement": vm.active_mainline_ruling.other_mainlines_statement,
                    "mainline_live_recorded": vm.active_mainline_ruling.mainline_live_recorded,
                }
                if vm.active_mainline_ruling is not None
                else None
            ),
        },
    }
    output_meta.parent.mkdir(parents=True, exist_ok=True)
    output_meta.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return meta


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="AlphaPilot 客户图文复盘日常生产入口（只消费 M14 结果集，不落 WR、不发布）"
    )
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--correlation-id")
    parser.add_argument("--daily-manifest", type=Path,
                        help="按日钉版 manifest JSON (AP-RECAP-DAILY-MANIFEST-v1)")
    parser.add_argument("--expected-manifest-sha256",
                        help="可选：核验 daily manifest SHA-256")
    parser.add_argument("--cw-ref",
                        help="可选：直接消费已装配的 M14 CW pinned_version_ref")
    parser.add_argument("--output-html", required=True, type=Path)
    parser.add_argument("--output-meta", required=True, type=Path)
    parser.add_argument("--stage4-output", type=Path)
    parser.add_argument("--top-n-themes", type=int, default=15)
    parser.add_argument("--extra-redaction-term", action="append", default=[])
    parser.add_argument(
        "--mainline-rulings",
        type=Path,
        default=DEFAULT_MAINLINE_RULINGS_PATH,
        help="版本化主线裁定记录 JSON（默认 apps/postmarket_recap/mainline_rulings.json）",
    )
    args = parser.parse_args(argv)
    meta = run_postmarket_recap(
        run_id=args.run_id,
        correlation_id=args.correlation_id,
        daily_manifest_path=args.daily_manifest,
        expected_manifest_sha256=args.expected_manifest_sha256,
        cw_ref=args.cw_ref,
        output_html=args.output_html,
        output_meta=args.output_meta,
        stage4_output=args.stage4_output,
        top_n_themes=args.top_n_themes,
        extra_redaction_terms=tuple(args.extra_redaction_term),
        mainline_rulings_path=args.mainline_rulings,
    )
    print(json.dumps({
        "app": meta["app"],
        "trade_date": meta["trade_date"],
        "html_path": meta["html_path"],
        "html_bytes": meta["html_bytes"],
        "html_sha256": meta["html_sha256"],
        "svg_chart_count": meta["redaction_audit"]["svg_chart_count"],
        "redaction_passed": meta["redaction_audit"]["passed"],
        "wr_persisted": meta["wr_persisted"],
        "published": meta["published"],
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
