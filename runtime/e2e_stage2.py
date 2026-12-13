"""AlphaPilot 阶段2装配根：M02/M04/M06/M07 接真 M12 的内部验收入口。

只跑调用方显式给定的 schema；默认 schema 是阶段2隔离 schema，但本文件
本身不决定何时真跑。5432 只读，5434 凭证只经 PGPASSFILE 引用。
CURRENT_READ，不宣称 PIT；缺 claims/draft/批次/保存资产时如实显形，
不造 ref、不缩窗、不跳日、不以另写 SQL 冒充落库资产硬锚。
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Mapping, Sequence

from core.contracts.m01 import (
    DirectorySnapshotRunAuditRecord, DirectorySnapshotView,
    snapshot_run_audit_entry,
)
from core.contracts.m04 import CANONICAL_ARTIFACT_ORDER
from core.contracts.m06 import DailyM04PinnedRefs
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.rs05_internal_anchor import ANCHOR_CUTOFF_AT, ANCHOR_TRADE_DATE
from runtime.e2e_stage1 import (
    M12_CONNECT_PARAMS, SIGNED_CATALOG_HASH, SIGNED_TAXONOMY_HASH,
    SIGNED_TAXONOMY_ROWS, SOURCE_DSN, V2_PATH, V2_SHA256, VERIFIED_BATCH_ID,
)
from runtime.e2e_stage2_common import PURPOSE, SCHEMA
from runtime.e2e_stage2_m02m04 import (
    FixedResearchClaimsPort, ResearchClaimsAssetRef, run_equity_daily_anchor,
    run_m02_day, run_m04_window,
)
from runtime.e2e_stage2_m06 import (
    M12M06SaveAdapter, M12M06UpstreamAdapter, Stage2M06Blocked,
    build_m06_window, draft_path_for, make_m06_contexts, prepare_research_pack,
    research_pack_json, run_m06_formal_candidates, run_research_for_candidate,
    split_candidates, verify_context_pair,
)
from runtime.e2e_stage2_m07 import make_m07_context, run_m07_for_candidates
from source_adapters.market.m01_postgres import PostgresM01Adapter, psycopg2_connection_factory
from source_adapters.market.m07_m01_bridge import M01PostgresM07Bridge
from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE, STAGE1_SHAPE, bootstrap_m12

M05_PINNED_REF = (
    "m12:CORE_AUTHORITATIVE:M05:FIXED_CANDIDATE_SET:"
    "m05-20261203-v1-9946ab9c0fffca16"
)
CLAIMS_MANIFEST_SCHEMA = "M04-RESEARCH-CLAIMS-MANIFEST-v1"
DRAFT_REGISTRATION_SCHEMA = "M06-RESEARCH-DRAFT-BINDING-REGISTRATION-v1"
DRAFT_REGISTRATION_NAME = "binding-registration.json"
_CLAIMS_LEGS = {"EVENT", "INDUSTRY_LOGIC"}
_M04_FIELDS = (
    "membership_manifest", "official_root_funding_scope", "jyhf_event_evidence",
    "jiuyan_event_evidence", "jiuyan_industry_logic_evidence",
)


class Stage2Blocked(RuntimeError):
    pass


@dataclass(frozen=True)
class Stage2RunResult:
    run_id: str
    output_path: Path
    failures: tuple[str, ...]
    m06_state: str
    m07_state: str


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {k: _jsonable(v) for k, v in asdict(value).items()}
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_jsonable(v) for v in value)
    return value


def _value(value: Any) -> Any:
    return value.value if isinstance(value, Enum) else value


def _readback_summary(readback: Any) -> Any:
    if readback is None:
        return None
    descriptor = getattr(readback, "descriptor", None)
    payload = getattr(readback, "payload_view", None)
    return {
        "read_status": _value(getattr(readback, "read_status", None)),
        "save_status": _value(getattr(readback, "save_status", None)),
        "pinned_version_ref": getattr(readback, "pinned_version_ref", None),
        "artifact_status": _value(getattr(readback, "artifact_status", None)),
        "descriptor": _jsonable(descriptor),
        "payload_type": type(payload).__name__ if payload is not None else None,
        "payload_content_digest": getattr(payload, "content_digest", None),
        "diagnostics": _jsonable(getattr(readback, "diagnostics", ())),
    }


def _asset_row(*, module: str, kind: str, trade_date: date, payload: Any,
               save_status: Any, pinned_ref: str | None, receipt: Any = None,
               readback: Any = None, diagnostics: Any = (),
               extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    status = getattr(payload, "artifact_status", None)
    if status is None:
        status = getattr(payload, "composite_status", None)
    row = {
        "producer_module": module,
        "artifact_kind": kind,
        "trade_date": trade_date.isoformat(),
        "artifact_status": _value(status),
        "content_digest": getattr(payload, "content_digest", None),
        "save_status": _value(save_status),
        "pinned_version_ref": pinned_ref,
        "receipt": _jsonable(receipt),
        "readback": _readback_summary(readback),
        "diagnostics": _jsonable(diagnostics),
        # 载荷自身诊断必须进对账：交接诊断为空不等于产物无 BLOCKED/缺口原因。
        "payload_diagnostics": _jsonable(getattr(payload, "diagnostics", ()) or ()),
    }
    if extra:
        row.update(extra)
    return row


def load_claims_assets(claims_dir: Path | None) -> tuple[dict[tuple[date, str], ResearchClaimsAssetRef], dict[str, Any]]:
    """claims 目录只认预先固定的 manifest SHA；现场不把自算 SHA 冒充 pin。

    目录/manifest 缺席是如实无资产；manifest 一旦存在但形状无效，则在
    任何写库前阻断，避免把损坏固定资产静默降成缺席。
    """
    if claims_dir is None:
        return {}, {"state": "ABSENT_PARAMETER", "assets": []}
    if not claims_dir.is_dir():
        return {}, {"state": "ABSENT_DIRECTORY", "directory": str(claims_dir), "assets": []}
    manifest_path = claims_dir / "manifest.json"
    if not manifest_path.is_file():
        return {}, {"state": "ABSENT_MANIFEST", "directory": str(claims_dir), "assets": []}
    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Stage2Blocked(f"claims manifest 不可读: {exc}") from exc
    if not isinstance(doc, dict) or set(doc) != {"schema", "assets"} \
            or doc["schema"] != CLAIMS_MANIFEST_SCHEMA or not isinstance(doc["assets"], list):
        raise Stage2Blocked("claims manifest 形状/schema 无效")
    assets: dict[tuple[date, str], ResearchClaimsAssetRef] = {}
    rows = []
    root = claims_dir.resolve()
    for item in doc["assets"]:
        if not isinstance(item, dict) or set(item) != {"trade_date", "leg", "path", "sha256"}:
            raise Stage2Blocked("claims manifest asset 键集无效")
        try:
            day = date.fromisoformat(item["trade_date"])
        except (TypeError, ValueError) as exc:
            raise Stage2Blocked("claims manifest trade_date 无效") from exc
        leg, rel, sha = item["leg"], item["path"], item["sha256"]
        if leg not in _CLAIMS_LEGS or not isinstance(rel, str) or not rel \
                or Path(rel).is_absolute() or not isinstance(sha, str) \
                or re.fullmatch(r"[0-9a-f]{64}", sha) is None:
            raise Stage2Blocked("claims manifest leg/path/sha256 无效")
        path = (root / rel).resolve()
        if root not in path.parents:
            raise Stage2Blocked("claims asset 路径越出 claims 目录")
        key = (day, leg)
        if key in assets:
            raise Stage2Blocked(f"claims manifest 重复键 {day} {leg}")
        assets[key] = ResearchClaimsAssetRef(path, sha)
        rows.append({"trade_date": day.isoformat(), "leg": leg,
                     "path": str(path), "sha256": sha})
    return assets, {
        "state": "MANIFEST_LOADED", "directory": str(claims_dir),
        "manifest": str(manifest_path),
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "assets": rows,
    }


def load_draft_registration(draft_dir: Path | None) -> tuple[dict[str, str], dict[str, Any]]:
    """draft 期望文件 SHA 只取预先固定的登记件，装配面不自算后自证。

    未给目录是如实无 draft；显式给目录则登记件必须存在且形状有效，
    目录内每份 draft 必须已登记、每份登记 draft 必须在场。任一不符在
    任何写库前阻断。文件字节与期望 SHA 的比对仍由 load_research_draft
    经 expected_file_sha256 执行，本函数不改判定判据。
    """
    if draft_dir is None:
        return {}, {"state": "ABSENT_PARAMETER", "drafts": []}
    if not draft_dir.is_dir():
        raise Stage2Blocked(f"draft 目录不存在: {draft_dir}")
    registration_path = draft_dir / DRAFT_REGISTRATION_NAME
    if not registration_path.is_file():
        raise Stage2Blocked("draft 登记件缺失: binding-registration.json")
    try:
        doc = json.loads(registration_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Stage2Blocked(f"draft 登记件不可读: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("schema") != DRAFT_REGISTRATION_SCHEMA \
            or not isinstance(doc.get("drafts"), list):
        raise Stage2Blocked("draft 登记件形状/schema 无效")
    expected: dict[str, str] = {}
    rows = []
    root = draft_dir.resolve()
    for item in doc["drafts"]:
        if not isinstance(item, dict):
            raise Stage2Blocked("draft 登记项无效")
        rep = item.get("representative_root_id")
        name = item.get("draft_file")
        sha = item.get("draft_file_sha256")
        if not isinstance(rep, str) or not rep or name != f"m06-research-draft-{rep}.json" \
                or not isinstance(sha, str) or re.fullmatch(r"[0-9a-f]{64}", sha) is None:
            raise Stage2Blocked(f"draft 登记项根/文件名/SHA 无效: {rep!r}")
        if rep in expected:
            raise Stage2Blocked(f"draft 登记重复根 {rep}")
        if not (root / name).is_file():
            raise Stage2Blocked(f"登记 draft 文件缺失: {name}")
        expected[rep] = sha
        rows.append({"representative_root_id": rep, "draft_file": name,
                     "expected_file_sha256": sha})
    present = {path.name for path in root.glob("m06-research-draft-*.json")}
    registered = {row["draft_file"] for row in rows}
    if present != registered:
        raise Stage2Blocked(
            f"draft 目录与登记不符: 未登记={sorted(present - registered)} "
            f"缺席={sorted(registered - present)}")
    return expected, {
        "state": "REGISTRATION_LOADED", "directory": str(draft_dir),
        "registration": str(registration_path),
        "registration_sha256": hashlib.sha256(registration_path.read_bytes()).hexdigest(),
        "drafts": rows,
    }


def _receipt_by_ref(receipts: Mapping[str, Any], pinned_ref: str | None) -> Any:
    if pinned_ref is None:
        return None
    return next((r for r in receipts.values()
                 if getattr(r, "pinned_version_ref", None) == pinned_ref), None)


def _readback_by_ref(readbacks: Mapping[str, Any], pinned_ref: str | None) -> Any:
    if pinned_ref is None:
        return None
    return next((r for r in readbacks.values()
                 if getattr(r, "pinned_version_ref", None) == pinned_ref), None)


def run_stage2(*, run_id: str, output_path: Path,
               correlation_id: str | None = None, schema: str = SCHEMA,
               claims_dir: Path | None = None, draft_dir: Path | None = None,
               research_pack_dir: Path | None = None,
               m05_pinned_ref: str = M05_PINNED_REF,
               source_dsn: str = SOURCE_DSN,
               pgpassfile: str | None = DEFAULT_PGPASSFILE) -> Stage2RunResult:
    if not run_id.strip():
        raise ValueError("run_id is required")
    correlation_id = correlation_id or run_id
    started = time.monotonic()
    timings: dict[str, float] = {}
    failures: list[str] = []
    assets: list[dict[str, Any]] = []
    claims_assets, claims_state = load_claims_assets(claims_dir)
    draft_expected_sha, draft_state = load_draft_registration(draft_dir)
    if hashlib.sha256(V2_PATH.read_bytes()).hexdigest() != V2_SHA256:
        raise Stage2Blocked("Julia v2 SHA-256 mismatch; stop")

    repository = bootstrap_m12(schema=schema, shape=STAGE1_SHAPE,
                               pgpassfile=pgpassfile, **M12_CONNECT_PARAMS)
    service = M12Service(repository)
    before = {"row_counts": repository.acceptance_row_counts(),
              "budget": _jsonable(repository.check_budget())}
    m01 = PostgresM01Adapter(psycopg2_connection_factory(source_dsn),
                             allowed_all_purposes={PURPOSE})
    t0 = time.monotonic()
    catalog = m01.read_official_l1_catalog(
        verified_batch_id=VERIFIED_BATCH_ID, purpose=PURPOSE,
        expected_content_hash=SIGNED_CATALOG_HASH)
    taxonomy = m01.read_taxonomy_edges(
        purpose=PURPOSE, signed_row_count=SIGNED_TAXONOMY_ROWS,
        signed_content_hash=SIGNED_TAXONOMY_HASH)
    if catalog.status != "COMPLETE" or taxonomy.status != "COMPLETE" \
            or catalog.content_identity is None or taxonomy.content_identity is None:
        raise Stage2Blocked(
            f"snapshot read blocked: catalog={catalog.status} {catalog.run_diagnostics}; "
            f"taxonomy={taxonomy.status} {taxonomy.run_diagnostics}")
    view = DirectorySnapshotView(catalog.content_identity, taxonomy.content_identity)
    audit = DirectorySnapshotRunAuditRecord(
        run_id=run_id, correlation_id=correlation_id,
        catalog=snapshot_run_audit_entry(
            catalog.content_identity, read_at=catalog.read_at,
            run_diagnostics=catalog.run_diagnostics),
        taxonomy=snapshot_run_audit_entry(
            taxonomy.content_identity, read_at=taxonomy.read_at,
            run_diagnostics=taxonomy.run_diagnostics))
    repository.append_directory_snapshot_audit(audit)  # 失败整跑停，业务零保存
    timings["directory"] = time.monotonic() - t0

    shadow_m06, real_m06 = make_m06_contexts(
        run_id=run_id, correlation_id=correlation_id,
        trade_date=ANCHOR_TRADE_DATE, cutoff_at=ANCHOR_CUTOFF_AT, purpose=PURPOSE)
    context_diags = verify_context_pair(shadow_m06, real_m06)
    if context_diags:
        raise Stage2Blocked(f"M06 双 context 不符: {context_diags}")
    upstream = M12M06UpstreamAdapter(
        service, real_context=real_m06, purpose=PURPOSE,
        cutoff_at=ANCHOR_CUTOFF_AT, expected_directory_view=view)
    try:
        candidate_set = upstream.preload_m05(m05_pinned_ref)
        window, calendar_diags = build_m06_window(
            m01, trade_date=ANCHOR_TRADE_DATE, purpose=PURPOSE)
    except Stage2M06Blocked as blocked:
        raise Stage2Blocked(f"M05 pinned/view 或 10 日窗口阻断: {blocked.diagnostics}") from blocked
    eligible, live, other = split_candidates(candidate_set)

    t0 = time.monotonic()
    m02 = run_m02_day(service=service, m01=m01, run_id=run_id,
                      correlation_id=correlation_id)
    timings["m02"] = time.monotonic() - t0
    m02_payload = m02.output.composite
    assets.append(_asset_row(
        module="M02", kind="MARKET_ENVIRONMENT_COMPOSITE",
        trade_date=ANCHOR_TRADE_DATE, payload=m02_payload,
        save_status=m02.output.save_status,
        pinned_ref=m02.output.pinned_version_ref,
        receipt=m02.adapter.last_receipt, readback=m02.adapter.last_readback,
        diagnostics=(*m02.output.handover_diagnostics, *m02.adapter.last_diagnostics),
        extra={"audit_record": _jsonable(m02.output.audit_record)}))
    if _value(m02.output.save_status) != "SAVED":
        failures.append("M02_NOT_SAVED")

    # 合同 §11.1 个股硬锚载体：M01 真读 000001.SZ -> M02 第二 kind 落库
    # + pinned 回读。读/组装阻断不造资产，失败显形进 failures 与硬锚段。
    t0 = time.monotonic()
    equity_anchor = run_equity_daily_anchor(
        service=service, m01=m01, context=m02.context, stock_id="000001.SZ")
    timings["m02_equity_anchor"] = time.monotonic() - t0
    if equity_anchor.product is not None:
        assets.append(_asset_row(
            module="M02", kind="EQUITY_DAILY_ANCHOR_SNAPSHOT",
            trade_date=ANCHOR_TRADE_DATE, payload=equity_anchor.product,
            save_status=equity_anchor.save_status,
            pinned_ref=(equity_anchor.receipt.pinned_version_ref
                        if equity_anchor.receipt is not None else None),
            receipt=equity_anchor.receipt, readback=equity_anchor.readback,
            diagnostics=equity_anchor.diagnostics,
            extra={"stock_id": equity_anchor.product.stock_id}))
    if equity_anchor.save_status != "SAVED":
        failures.append("M02_EQUITY_ANCHOR_NOT_SAVED")

    t0 = time.monotonic()
    claims_port = FixedResearchClaimsPort(m01=m01, purpose=PURPOSE, assets=claims_assets)
    m04_days, headers = run_m04_window(
        service=service, m01=m01, catalog=catalog, taxonomy=taxonomy,
        directory_view=view, trade_dates=window.trading_dates, run_id=run_id,
        correlation_id=correlation_id, semantic_port=claims_port)
    timings["m04_window"] = time.monotonic() - t0
    m04_rows = []
    for day_result in m04_days:
        output = day_result.output
        payloads = dict(zip(CANONICAL_ARTIFACT_ORDER,
                            (getattr(output, f) for f in _M04_FIELDS)))
        handovers = {r.artifact_kind: r for r in output.handover_results}
        day_rows = []
        for kind in CANONICAL_ARTIFACT_ORDER:
            handover = handovers.get(kind)
            row = _asset_row(
                module="M04", kind=kind, trade_date=output.trade_date,
                payload=payloads[kind],
                save_status=handover.save_status if handover else "NOT_ATTEMPTED",
                pinned_ref=handover.pinned_version_ref if handover else None,
                receipt=day_result.adapter.receipts.get(kind),
                readback=day_result.adapter.readbacks.get(kind),
                diagnostics=(
                    *(handover.handover_diagnostics if handover else ()),
                    *day_result.adapter.diagnostics.get(kind, ())))
            assets.append(row)
            day_rows.append(row)
            if row["save_status"] != "SAVED":
                failures.append(f"M04_NOT_SAVED:{output.trade_date}:{kind}")
        m04_rows.append({
            "trade_date": output.trade_date.isoformat(),
            "job_status": _value(output.job_status),
            "job_diagnostics": _jsonable(output.job_diagnostics),
            "discovery_diagnostics": _jsonable(day_result.discovery_diagnostics),
            "jiuyan_header": _jsonable(headers.get(output.trade_date)),
            "assets": day_rows,
        })

    # M06：30 个三轨 ref 任一缺失即整单 BLOCKED，不造 ref、不让引擎误吞缺日。
    t0 = time.monotonic()
    m06_state = "COMPLETED"
    m06_rows: list[dict[str, Any]] = []
    m06_blocked_diags: Any = ()
    refs_by_date = []
    missing_refs = []
    for day_result in m04_days:
        refs = day_result.pinned_refs
        needed = (refs.get("JYHF_EVENT_EVIDENCE"), refs.get("JIUYAN_EVENT_EVIDENCE"),
                  refs.get("JIUYAN_INDUSTRY_LOGIC_EVIDENCE"))
        if any(ref is None for ref in needed):
            missing_refs.append(day_result.output.trade_date.isoformat())
        else:
            refs_by_date.append(DailyM04PinnedRefs(
                day_result.output.trade_date, needed[0], needed[1], needed[2]))
    verified_tracks = ()
    if missing_refs:
        m06_state = "BLOCKED"
        m06_blocked_diags = [{"code": "M06_WINDOW_BLOCKED_STAGE2",
                              "message": f"M04 三轨 pinned ref 缺失日期: {missing_refs}"}]
    else:
        try:
            verified_tracks = upstream.preload_window(
                evaluation_window=window, refs_by_date=refs_by_date)
        except Stage2M06Blocked as blocked:
            m06_state = "BLOCKED"
            m06_blocked_diags = _jsonable(blocked.diagnostics)
    if m06_state == "BLOCKED":
        failures.append("M06_WINDOW_BLOCKED")
        m06_rows = [{"representative_root_id": c.representative_root_id,
                     "state": "NOT_RUN", "diagnostics": m06_blocked_diags}
                    for c in eligible]
    else:
        saver = M12M06SaveAdapter(service, real_context=real_m06,
                                   shadow_context=shadow_m06)
        records = run_m06_formal_candidates(
            upstream=upstream, saver=saver, shadow_context=shadow_m06,
            evaluation_window=window, refs_by_date=refs_by_date,
            candidate_set=candidate_set, m05_pinned_version_ref=m05_pinned_ref,
            run_id=run_id, purpose=PURPOSE, cutoff_at=ANCHOR_CUTOFF_AT,
            trade_date=ANCHOR_TRADE_DATE)
        if research_pack_dir is not None:
            research_pack_dir.mkdir(parents=True, exist_ok=True)
        for record in records:
            output = record.output
            result = output.result if output else None
            formal = _asset_row(
                module="M06", kind="INDUSTRY_LOGIC_EVALUATION",
                trade_date=ANCHOR_TRADE_DATE, payload=result,
                save_status=output.save_status if output else "NOT_ATTEMPTED",
                pinned_ref=output.pinned_version_ref if output else None,
                receipt=_receipt_by_ref(saver.receipts,
                                        output.pinned_version_ref if output else None),
                readback=_readback_by_ref(saver.readbacks,
                                          output.pinned_version_ref if output else None),
                diagnostics=(*record.blocked_diagnostics,
                             *(output.handover_diagnostics if output else ())),
                extra={
                    "representative_root_id": record.representative_root_id,
                    "job_status": _value(output.job_status) if output else "BLOCKED",
                    "evaluation_version": getattr(result, "evaluation_version", None),
                    "rejection_info": _jsonable(getattr(result, "rejection_info", None)),
                    "stage_statuses": _jsonable(getattr(result, "stage_statuses", None)),
                })
            assets.append(formal)
            if formal["save_status"] == "SAVE_FAILED":
                failures.append(f"M06_FORMAL_SAVE_FAILED:{record.representative_root_id}")
            try:
                pack = prepare_research_pack(record=record, verified_tracks=verified_tracks)
            except Stage2M06Blocked as blocked:
                research = {"state": "BLOCKED",
                            "representative_root_id": record.representative_root_id,
                            "diagnostics": _jsonable(blocked.diagnostics)}
            else:
                if research_pack_dir is not None:
                    pack_path = research_pack_dir / (
                        f"m06-research-pack-{record.representative_root_id}.json")
                    pack_path.write_text(
                        json.dumps(research_pack_json(pack), ensure_ascii=False,
                                   indent=2, sort_keys=True) + "\n", encoding="utf-8")
                draft_path = (draft_path_for(draft_dir, record.representative_root_id)
                              if draft_dir is not None else None)
                run = run_research_for_candidate(
                    pack=pack, draft_path=draft_path, saver=saver,
                    expected_file_sha256=draft_expected_sha.get(
                        record.representative_root_id))
                research = _asset_row(
                    module="M06", kind="INDUSTRY_LOGIC_RESEARCH_EVALUATION",
                    trade_date=ANCHOR_TRADE_DATE, payload=run.product,
                    save_status=run.state, pinned_ref=run.pinned_version_ref,
                    receipt=_receipt_by_ref(saver.receipts, run.pinned_version_ref),
                    readback=_readback_by_ref(saver.readbacks, run.pinned_version_ref),
                    diagnostics=run.diagnostics,
                    extra={"state": run.state,
                           "representative_root_id": run.representative_root_id,
                           "evidence_count": run.evidence_count,
                           "evidence_ref_set_digest": run.evidence_ref_set_digest,
                           "draft_path": str(draft_path) if draft_path else None,
                           "draft_expected_file_sha256": draft_expected_sha.get(
                               record.representative_root_id)})
                if run.product is not None:
                    assets.append(research)
                if run.state == "SAVE_FAILED":
                    failures.append(f"M06_RESEARCH_SAVE_FAILED:{record.representative_root_id}")
            m06_rows.append({"representative_root_id": record.representative_root_id,
                             "formal": formal, "research": research})
    timings["m06"] = time.monotonic() - t0

    # M07：只接 eligible M05 候选；T 日批次/funding ref 缺失整段如实 BLOCKED。
    t0 = time.monotonic()
    m07_rows: list[dict[str, Any]] = []
    t_day = next((d for d in m04_days if d.output.trade_date == ANCHOR_TRADE_DATE), None)
    funding_ref = t_day.pinned_refs.get("OFFICIAL_ROOT_FUNDING_SCOPE") if t_day else None
    header = headers.get(ANCHOR_TRADE_DATE)
    if funding_ref is None or header is None:
        m07_state = "BLOCKED"
        failures.append("M07_T_DAY_BINDING_BLOCKED")
        diag = [{"code": "M07_T_DAY_BINDING_BLOCKED_STAGE2",
                 "message": "T 日 M04 funding pinned ref 或唯一 committed 韭研批次缺失；不猜批、不造 ref"}]
        m07_rows = [{"representative_root_id": c.representative_root_id,
                     "state": "NOT_RUN", "diagnostics": diag} for c in eligible]
    else:
        m07_state = "COMPLETED"
        context = make_m07_context(run_id=run_id, correlation_id=correlation_id,
                                   trade_date=ANCHOR_TRADE_DATE, purpose=PURPOSE)
        outputs = run_m07_for_candidates(
            eligible, service=service, context=context, catalog_snapshot=catalog,
            m01_bridge=M01PostgresM07Bridge(m01),
            candidate_set_version=candidate_set.candidate_set_version,
            m05_pinned_version_ref=m05_pinned_ref,
            m04_official_scope_pinned_ref=funding_ref,
            jiuyan_batch_id=header.batch_id,
            jiuyan_source_sha256=header.source_sha256)
        for candidate, (output, adapter) in zip(eligible, outputs):
            result = output.result
            row = _asset_row(
                module="M07", kind="MARKET_RECOGNITION_RESULT",
                trade_date=ANCHOR_TRADE_DATE, payload=result,
                save_status=output.save_status, pinned_ref=output.pinned_version_ref,
                receipt=adapter.last_receipt, readback=adapter.last_readback,
                diagnostics=output.handover_diagnostics,
                extra={
                    "representative_root_id": candidate.representative_root_id,
                    "job_status": _value(output.job_status),
                    "scope_coverage_state": _value(getattr(result, "scope_coverage_state", None)),
                    "effective_market_state": _value(getattr(result, "effective_market_state", None)),
                    "b2_market_grade": _jsonable(getattr(result, "b2_market_grade", None)),
                    "result_diagnostics": _jsonable(getattr(result, "diagnostics", ())),
                })
            assets.append(row)
            m07_rows.append(row)
            if row["save_status"] == "SAVE_FAILED":
                failures.append(f"M07_SAVE_FAILED:{candidate.representative_root_id}")
    timings["m07"] = time.monotonic() - t0

    # 硬锚只从 pinned 回读资产取（M02 复合 + 个股硬锚）；无回读即
    # NOT_RUN，绝不另写 SQL 查对。期望值只在本对账面，不进生产代码。
    stock_payload = getattr(equity_anchor.readback, "payload_view", None)
    stock_expected = {"open": "12.18", "high": "12.20",
                      "low": "12.02", "close": "12.10"}
    if stock_payload is None or equity_anchor.save_status != "SAVED":
        stock_anchor: dict[str, Any] = {
            "state": "NOT_RUN", "expected": stock_expected,
            "reason": "个股硬锚资产未保存/无 pinned 回读；不以 SQL 冒充资产值",
            "diagnostics": _jsonable(equity_anchor.diagnostics)}
    else:
        stock_actual = {f: str(getattr(stock_payload, f)) for f in stock_expected}
        stock_anchor = {
            "state": "READ_FROM_PINNED_EQUITY_ANCHOR",
            "pinned_version_ref": equity_anchor.receipt.pinned_version_ref,
            "content_digest": stock_payload.content_digest,
            "stock_id": stock_payload.stock_id,
            "actual": stock_actual, "expected": stock_expected,
            # 源 numeric(12,4) 原值与合同 2 位字面 Decimal 严格等
            # （Decimal("12.1800") == Decimal("12.18")），无容差。
            "match": {f: getattr(stock_payload, f) == Decimal(v)
                      for f, v in stock_expected.items()},
            "pre_close": str(stock_payload.pre_close),
            "pct_chg": str(stock_payload.pct_chg),
            "source": stock_payload.source,
            "read_source": stock_payload.read_source,
            "read_quality": stock_payload.read_quality,
            "artifact_status": stock_payload.artifact_status.value,
            "diagnostics": _jsonable(stock_payload.diagnostics),
        }
        stock_anchor["all_match"] = all(stock_anchor["match"].values())
    readback_payload = getattr(m02.adapter.last_readback, "payload_view", None)
    if readback_payload is None:
        anchors: dict[str, Any] = {"state": "NOT_RUN",
                                   "reason": "M02 pinned 回读资产缺失",
                                   "stock_000001_sz_ohlc": stock_anchor}
        differences = [{"field": "m02_hard_anchors", "classification": "UNKNOWN-BLOCKED",
                        "evidence": "M02 readback absent", "disposition": "NOT_RUN"}]
    else:
        close = next((f.value for f in readback_payload.e01.f01_fields
                      if f.index_id == "1:000001" and f.field_name == "close"), None)
        index_ids = sorted({f.index_id for f in readback_payload.e01.f01_fields})
        e02, e05 = readback_payload.e02, readback_payload.e05
        anchors = {
            "state": "READ_FROM_PINNED_M02",
            "pinned_version_ref": m02.output.pinned_version_ref,
            "sse_close_raw": str(close) if close is not None else None,
            "sse_close_expected": "3664.021",
            "sse_close_match": close == Decimal("3664.021"),
            "index_ids": index_ids, "index_count": len(index_ids),
            "breadth": {"total": e02.total_count, "advance": e02.advance_count,
                        "decline": e02.decline_count, "flat": e02.flat_count,
                        "known": e02.known_count, "unknown": e02.unknown_count},
            "breadth_expected": {"total": 5576, "advance": 3534,
                                 "decline": 1866, "flat": 176},
            "big_loss_count": e05.big_loss_count,
            "big_loss_threshold_pct": str(e05.big_loss_threshold_pct),
            "big_loss_expected_le_minus_5": 117,
            "stock_000001_sz_ohlc": stock_anchor,
        }
        differences = [
            {"field": "b2_rank_universe", "classification": "口径差（事前登记）",
             "evidence": "M04 全部 verified 官方根+并集成员，非 mf 843 根/直属",
             "disposition": "不事后放宽"},
        ]
        if e05.big_loss_count == 117:
            differences.append({
                "field": "big_loss_count", "ap": 117, "v2": 116,
                "classification": "口径差（事前登记）",
                "evidence": "AP <=-5%; v2 <-5%", "disposition": "保留差异"})
        elif e05.big_loss_count != 116:
            differences.append({
                "field": "big_loss_count", "ap": e05.big_loss_count, "v2": 116,
                "classification": "UNKNOWN-BLOCKED",
                "evidence": "非事前登记 117/116 形态", "disposition": "须调查，不自定 BUG"})
        if len(index_ids) == 7:
            differences.append({
                "field": "index_rows", "ap": 7, "v2": 5,
                "classification": "源数据更正",
                "evidence": "CURRENT_READ 源补数，七指固定集",
                "disposition": "保留差异，不宣称当时可见"})
        if not anchors["sse_close_match"]:
            differences.append({
                "field": "sse_close", "ap": anchors["sse_close_raw"], "v2": "3664.021",
                "classification": "UNKNOWN-BLOCKED",
                "evidence": "M02 pinned E01", "disposition": "须调查"})
        actual_breadth = {k: anchors["breadth"][k] for k in anchors["breadth_expected"]}
        if actual_breadth != anchors["breadth_expected"]:
            differences.append({
                "field": "breadth", "ap": actual_breadth,
                "v2": anchors["breadth_expected"], "classification": "UNKNOWN-BLOCKED",
                "evidence": "M02 pinned E02", "disposition": "须调查"})
    if not stock_anchor.get("all_match"):
        differences.append({
            "field": "stock_000001_sz_ohlc",
            "ap": stock_anchor.get("actual"), "v2": stock_expected,
            "classification": "UNKNOWN-BLOCKED",
            "evidence": stock_anchor.get("pinned_version_ref") or stock_anchor["state"],
            "disposition": "须调查" if stock_anchor["state"] != "NOT_RUN" else "NOT_RUN"})
    if claims_state["state"] != "MANIFEST_LOADED":
        differences.append({
            "field": "m04_research_claims", "classification": "UNKNOWN-BLOCKED",
            "evidence": _jsonable(claims_state),
            "disposition": "研究腿如实 NOT_ENABLED/NOT_EVALUABLE，不造 claims"})

    after = {"row_counts": repository.acceptance_row_counts(),
             "budget": _jsonable(repository.check_budget())}
    timings["total"] = time.monotonic() - started
    not_run = [
        {"item": "formal_s_leg", "state": "NOT_RUN", "reason": "正式语义 S 腿不启用"},
        {"item": "live_candidates", "state": "NOT_RUN",
         "representative_root_ids": [c.representative_root_id for c in live]},
        {"item": "other_candidates", "state": "NOT_RUN",
         "representative_root_ids": [c.representative_root_id for c in other]},
        {"item": "m03_history_enhancement", "state": "NOT_RUN"},
        {"item": "pit", "state": "NOT_RUN", "reason": "CURRENT_READ"},
        {"item": "dump_and_restore_drill", "state": "NOT_RUN",
         "reason": "装配根不做 dump；出口手工 dump 另行执行并单独校验，"
                   "恢复演练 NOT_RUN"},
        {"item": "contract_section_4_six", "state": "UNKNOWN",
         "items": ["统一日历", "主板身份源", "大阳线等号", "87/88/91", "停牌", "Q-09"]},
    ]
    document = {
        "stage": "e2e-stage2", "run_id": run_id, "correlation_id": correlation_id,
        "trade_date": ANCHOR_TRADE_DATE.isoformat(),
        "cutoff_at": ANCHOR_CUTOFF_AT.isoformat(), "schema": schema,
        "read_semantics": "CURRENT_READ", "purpose": PURPOSE,
        "v2": {"path": str(V2_PATH), "sha256": V2_SHA256},
        "directory_view": _jsonable(view), "directory_audit": _jsonable(audit),
        "m05": {"pinned_version_ref": m05_pinned_ref,
                "candidate_set_version": candidate_set.candidate_set_version,
                "content_digest": candidate_set.content_digest,
                "descriptor": _jsonable(upstream.m05_descriptor),
                "counts": {"eligible": len(eligible), "live": len(live),
                           "other": len(other), "total": len(candidate_set.candidates)}},
        "window": _jsonable(window), "calendar_diagnostics": _jsonable(calendar_diags),
        "claims": claims_state,
        "draft_dir": str(draft_dir) if draft_dir else None,
        "drafts": draft_state,
        "research_pack_dir": str(research_pack_dir) if research_pack_dir else None,
        "m04_days": m04_rows,
        "m06": {"state": m06_state, "blocked_diagnostics": m06_blocked_diags,
                "rows": m06_rows},
        "m07": {"state": m07_state, "funding_pinned_ref": funding_ref,
                "jiuyan_header": _jsonable(header), "rows": m07_rows},
        "assets": assets,
        "asset_counts": dict(Counter(
            f"{r['producer_module']}:{r['artifact_kind']}:{r['save_status']}"
            for r in assets)),
        "hard_anchors": anchors, "differences": differences, "not_run": not_run,
        "row_counts_and_budget": {"before": before, "after": after},
        "timings_seconds": timings, "failures": failures,
        "disclosures": [
            "CURRENT_READ; not PIT",
            "正式 S 腿 NOT_ENABLED；研究产物隔离，永不进 M08 正式消费",
            "parameter_version 不落 descriptor 标量列；handover_edges 保存侧不落库，阶段2不加 DDL",
            "M06 F5/NOT_ATTEMPTED 与 M07 None scope 不保存均逐候选显形",
            "SSE 日历非全市场已证明；合同 §4 六项 UNKNOWN",
            "public 只只读核行数，装配根不对 public bootstrap/ensure",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    return Stage2RunResult(run_id, output_path, tuple(failures), m06_state, m07_state)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AlphaPilot 阶段2内部验收装配根")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--correlation-id")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--schema", default=SCHEMA)
    parser.add_argument("--claims-dir", type=Path)
    parser.add_argument("--draft-dir", type=Path)
    parser.add_argument("--research-pack-dir", type=Path)
    parser.add_argument("--m05-pinned-ref", default=M05_PINNED_REF)
    args = parser.parse_args(argv)
    result = run_stage2(
        run_id=args.run_id, correlation_id=args.correlation_id,
        output_path=args.output, schema=args.schema, claims_dir=args.claims_dir,
        draft_dir=args.draft_dir, research_pack_dir=args.research_pack_dir,
        m05_pinned_ref=args.m05_pinned_ref)
    print(json.dumps(_jsonable(result), ensure_ascii=False, sort_keys=True))
    return 0 if not result.failures else 2


if __name__ == "__main__":
    sys.exit(main())
