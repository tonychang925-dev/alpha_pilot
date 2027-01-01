"""AlphaPilot 阶段4装配根（包 E）：M14 结果集 + M13 内部预览真接线。

依据：派单 #15 7685077666、Mira 批复 7685895145、补批 7686058926、
合同形状确认 7686719373、实施规格包 E / §五硬门时序。

四步时序（B4-01）结构性落码：①对齐实现硬门全 False；②对齐证明
原件；③Mira 预审；④批后单独提交翻门（只含常量+头注）。本入口在
任一正式硬门为 False 时，**连库之前**即回 BLOCKED/NOT_RUN 文档：
零 bootstrap、零上游读（不落正式 schema 审计）、零 CW/WR；
``persist_to_wr=False`` 不绕门（它只许翻门后真实 bytes 测算，
B4-14）。引擎内硬门（M14 五门、M13 ``AP_R26_PAYLOAD_SHAPE_FROZEN``、
CW/WR verifier 合取）是第二、三道，本入口前置核不替代它们。
B-①/A12/委派/多版本恒 False，不在本入口放行清单内。

翻门后正式路径：原件链取版（适配层，禁扫库/latest）→ 适配层真读
descriptor 派生 CW 版本 → 真实 M14（四端口同一 M12Service，逐槽读
后即核边、attestation、保存 CW）→ CW 逐字段回读 → 适配层真读 CW
派生 WR 版本 → 真实 M13（五端口同一 M12Service，stale 端口 None 恒
STALE_CHECK_UNKNOWN）→ WR 回读/三处一致/副作用。只 INTERNAL_PREVIEW，
报告恒 WITHHELD、NOT_APPROVED、NOT_PUBLISHED；零批准、零发布、零
客户面、零正式 S 腿、零种子/CMD。拒绝 public schema；凭证只经
PGPASSFILE 引用不读值；run_id 只进上下文与运行记录，恒不进自然键、
摘要或 idempotency meta。CURRENT_READ，不宣称 PIT。

bytes 限长（B4-14）：真实 ``final_html_bytes`` 实测后，Mira #15
7688397123 确认登记表 16 MiB 工程硬限并注册唯一 M13 草稿路由；
本入口不写第二份限长字面，``persist_to_wr=False`` 仍只测算。
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
import hashlib
import json
from pathlib import Path
import sys
import time
from typing import Any, Mapping, Sequence

from core.contracts.m05 import SaveStatus
from core.contracts.m12 import SnapshotDomain
from core.contracts.m13 import (
    AudienceView, M13OperationKind, M13RequestContext,
    ReportGenerationRequest, ReportType,
)
from core.contracts.m14 import (
    ExplicitRestrictedDisclosureRefBinding, ExplicitReusedPinnedRefBinding,
    PostMarketAssemblyRequest,
)
from engines.support_engine import m13_report, m14_assembly
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.m13_report import M13ReportService
from engines.support_engine.m14_assembly import M14WorkshopAssemblyService
from runtime import e2e_stage4_registry as REG
from runtime.e2e_stage1 import M12_CONNECT_PARAMS
from runtime.e2e_stage4_adapters import (
    FORMAL_SCHEMA, PURPOSE, SideEffectCheckFailed, Stage4Blocked,
    check_side_effects, derive_cw_request_version, derive_wr_request_version,
    load_daily_manifest_document, load_daily_stage4_bindings_with_state,
    load_stage4_bindings_with_state, make_context, read_pinned_checked,
    readback_cw, readback_wr, reused_bindings, side_effect_snapshot,
    three_place_consistency,
)
from runtime.formal_db_invariants import FORMAL_DBNAME
from source_adapters.market.m12_postgres import (
    DEFAULT_PGPASSFILE, STAGE1_SHAPE, bootstrap_m12,
)

TRADE_DATE = date(2026, 12, 3)
CUTOFF_AT = datetime(2026, 12, 3, 23, 59, 59,
                     tzinfo=timezone(timedelta(hours=8)))

# 正式正向硬门（规格 §五表）：任一 False 即连库前阻断。保持 False 的
# B-①/A12/委派/多版本不在此表，翻它们不是本阶段动作。
_FORMAL_GATES = (
    ("AP_R26_PAYLOAD_SHAPE_FROZEN", m13_report),
    ("OPEN_M14_01_ALIGNMENT_FROZEN", m14_assembly),
    ("OPEN_M14_02_SLOT_LIST_FROZEN", m14_assembly),
    ("OPEN_M14_05_DIGEST_REGISTERED_M12", m14_assembly),
    ("CLOSED_PREDICATE_REGISTRY_GOVERNANCE_FROZEN", m14_assembly),
    ("M12_DESCRIPTOR_TARGET_SCOPE_KEY_FROZEN", m14_assembly),
)
# OPEN-M14-03 已于 2026-12-28 冻结（白名单 requested_return_unit），
# 不再列入 held_false；A12 正向路径见 m14_assembly._assemble_a12。
_HELD_GATES = (
    "FIELD_COMPLETENESS_TRUSTED_AUTHORITY_FROZEN",
    "OPEN_M14_04_DELEGATION_POLICY_FROZEN",
    "OPEN_M14_06_MULTI_VERSION_RULE_FROZEN",
    "A12_SCHEMA_VALIDATOR_REGISTRY_FROZEN",
)


def hard_gate_state() -> dict[str, Any]:
    """现场读引擎常量（不缓存导入时值，不提供开关/环境变量旁路）。"""
    formal = {name: getattr(module, name) is True
              for name, module in _FORMAL_GATES}
    return {"formal": formal,
            "held_false": {name: getattr(m14_assembly, name) is True
                           for name in _HELD_GATES},
            "all_formal_true": all(formal.values())}


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {k: _jsonable(v) for k, v in asdict(value).items()}
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (Decimal,)):
        return str(value)
    if isinstance(value, bytes):
        return {"bytes": len(value),
                "sha256": hashlib.sha256(value).hexdigest()}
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


def _write(output_path: Path, document: dict[str, Any]) -> dict[str, Any]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n", encoding="utf-8")
    return document


def run_stage4(*, run_id: str, output_path: Path,
               correlation_id: str | None = None,
               schema: str = FORMAL_SCHEMA, trade_date: date = TRADE_DATE,
               cutoff_at: datetime = CUTOFF_AT, persist_to_wr: bool = True,
               pgpassfile: str | None = DEFAULT_PGPASSFILE,
               html_path: Path | None = None,
               daily_manifest_path: Path | None = None,
               expected_manifest_sha256: str | None = None,
               purpose: str | None = None,
               connect_params: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """阶段4唯一装配入口；支持旧 12-03 验收链与按日钉版 daily manifest。"""
    if not run_id.strip():
        raise Stage4Blocked("run_id 必须非空")
    if type(persist_to_wr) is not bool:
        raise Stage4Blocked("persist_to_wr 须 exact bool")

    active_connect = dict(connect_params or M12_CONNECT_PARAMS)
    active_purpose = purpose or PURPOSE
    if daily_manifest_path is not None:
        manifest_doc, _m_size, _m_sha = load_daily_manifest_document(
            daily_manifest_path,
            expected_manifest_sha256=expected_manifest_sha256,
        )
        trade_date = date.fromisoformat(manifest_doc["trade_date"])
        cutoff_at = datetime.fromisoformat(manifest_doc["cutoff_at"])
        schema = manifest_doc["schema"]
        active_purpose = manifest_doc["purpose"]
        active_connect["dbname"] = manifest_doc["dbname"]
        if trade_date != TRADE_DATE and active_connect["dbname"] == FORMAL_DBNAME:
            raise Stage4Blocked(
                f"非 12-03 交易日 {trade_date.isoformat()} 禁止写正式库 {FORMAL_DBNAME}；"
                "必须绑定独立隔离库 alphapilot_cmd_iso_*"
            )
    else:
        if trade_date != TRADE_DATE or cutoff_at != CUTOFF_AT:
            raise Stage4Blocked("未提供 daily manifest 时，阶段4只跑 2026-12-03 全链 cutoff 字面")

    if schema == "public" or not schema.strip():
        raise Stage4Blocked("阶段4拒绝 public/空 schema")
    correlation_id = correlation_id or run_id
    started = time.monotonic()
    base: dict[str, Any] = {
        "stage": "e2e-stage4", "run_id": run_id,
        "correlation_id": correlation_id, "trade_date": trade_date.isoformat(),
        "cutoff_at": cutoff_at.isoformat(), "dbname": active_connect["dbname"],
        "schema": schema,
        "read_semantics": REG.READ_SEMANTICS, "purpose": active_purpose,
        "plan_id": REG.PLAN_ID, "plan_version": REG.PLAN_VERSION,
        "audience_view": AudienceView.INTERNAL_PREVIEW.value,
        "persist_to_wr": persist_to_wr, "hard_gates": hard_gate_state(),
        "disclosures": [
            "CURRENT_READ; not PIT",
            "仅 INTERNAL_PREVIEW，报告恒 WITHHELD；零批准、零发布、零客户面",
            "正式 S 腿 NOT_ENABLED；龙虎榜无供应口披露缺失",
            "RS-05 内部验收锚，非 AlphaPilot 正式历史",
            "stale 恒 STALE_CHECK_UNKNOWN，不发明保留期规则",
            "正式库只只读核不变量，装配根不对 public bootstrap/ensure",
            "单 SELECT 隐式事务行快照 + 不可变触发器；不宣称 REPEATABLE READ",
        ],
    }
    if not base["hard_gates"]["all_formal_true"]:
        # B4-01：连库之前结构性阻断。persist_to_wr=False 同样到此为止，
        # 不以试渲染/测算名义绕门；正式 schema 零审计、零资产变动。
        return _write(output_path, {**base,
            "status": "BLOCKED", "cw_save_status": "NOT_ATTEMPTED",
            "wr_save_status": "NOT_ATTEMPTED",
            "publish_eligibility": "WITHHELD", "failures": [],
            "not_run": [
                {"item": "formal_cw", "state": "NOT_RUN",
                 "reason": "B4-01 对齐证明未预审翻门"},
                {"item": "formal_m13_generate", "state": "NOT_RUN",
                 "reason": "AP_R26_PAYLOAD_SHAPE_FROZEN=False，C2-C6 不可达"},
                {"item": "formal_wr", "state": "NOT_RUN",
                 "reason": "B4-01 正式硬门未全开，正式 WR 不可达"},
                {"item": "bytes_measurement", "state": "NOT_RUN",
                 "reason": "persist_to_wr=False 只许翻门后测算，不绕门"},
            ],
            "timings_seconds": {"total": time.monotonic() - started}})

    repository = bootstrap_m12(schema=schema, shape=STAGE1_SHAPE,
                               pgpassfile=pgpassfile, **active_connect)
    service = M12Service(repository)
    before = side_effect_snapshot(repository, pgpassfile=pgpassfile)
    ctx14 = make_context(REG.M14_M12_PRINCIPAL, run_id=run_id,
                         correlation_id=correlation_id, trade_date=trade_date,
                         cutoff_at=cutoff_at, purpose=active_purpose)
    if daily_manifest_path is not None:
        bindings, source_state = load_daily_stage4_bindings_with_state(
            service, context=ctx14, manifest_path=daily_manifest_path,
            expected_manifest_sha256=expected_manifest_sha256)
    else:
        bindings, source_state = load_stage4_bindings_with_state(
            service, context=ctx14)
    cw_version = derive_cw_request_version(
        service, bindings=bindings, trade_date=trade_date,
        cutoff_at=cutoff_at, context=ctx14)
    request = PostMarketAssemblyRequest(
        run_id=run_id, correlation_id=correlation_id,
        verified_caller_principal=REG.M14_PRINCIPAL, declared_caller_id="M14",
        execution_mode=REG.EXECUTION_MODE, trade_date=trade_date,
        cutoff_at=cutoff_at, read_semantics=REG.READ_SEMANTICS,
        purpose=active_purpose, plan_id=REG.PLAN_ID, plan_version=REG.PLAN_VERSION,
        result_set_version=cw_version,
        rs05_snapshot_versions=((SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                 bindings.rs05_snapshot_version),),
        explicit_input_batches=(),
        reused_pinned_refs=tuple(
            ExplicitReusedPinnedRefBinding(n, t, r)
            for n, t, r in reused_bindings(bindings)),
        recipe_parameters={"recipe_digest": REG.RECIPE_DIGEST},
        filter_rationale_refs=REG.FILTER_RATIONALE_REFS,
        parent_result_set_version_ref=None, persist_to_cw=True,
        restricted_disclosure_refs=(ExplicitRestrictedDisclosureRefBinding(
            REG.HARD_ANCHOR_DISCLOSURE_ID, REG.HARD_ANCHOR_STOCK_ID,
            bindings.hard_anchor_ref),))
    m14 = M14WorkshopAssemblyService(
        pinned_read_port=service, formal_history_port=service,
        handover_port=service, write_port=service, delegated_port=None)
    assembled = m14.assemble_post_market_review(
        request=request, approved_recipe=REG.RECIPE)
    failures: list[str] = []
    cw_ref = assembled.delivery_ref.pinned_result_set_ref
    document: dict[str, Any] = {**base, "input_source": source_state,
        "bindings": _jsonable(bindings), "cw_version": cw_version,
        "m14": {"assembly_status": assembled.assembly_status.value,
                "cw_save_status": assembled.cw_save_status.value,
                "publish_eligibility": assembled.publish_eligibility.value,
                "job_status": assembled.job_status.value,
                "cw_ref": cw_ref,
                "m13_handoff_ready": assembled.delivery_ref.m13_handoff_ready,
                "idempotent_reused":
                    assembled.execution_metadata.idempotent_reused,
                "receipt": _jsonable(assembled.execution_metadata.cw_receipt),
                "error_codes": [c.value for c in assembled.error_codes]}}
    if assembled.cw_save_status is not SaveStatus.SAVED \
            or assembled.result_set is None or not cw_ref:
        failures.append("CW_NOT_SAVED")
        return _write(output_path, {**document, "status": "BLOCKED",
            "failures": failures,
            "row_counts_and_budget": {"before": _jsonable(before),
                "after": _jsonable(side_effect_snapshot(repository, pgpassfile=pgpassfile))},
            "timings_seconds": {"total": time.monotonic() - started}})

    cw = readback_cw(service, ctx14, cw_ref,
                     expected_payload=assembled.result_set)
    document["cw"] = {
        "ref": cw_ref, "digest": cw.descriptor.content_digest,
        "manifest_count": len(cw.payload_view.result_set_manifest),
        "pinned_count": len(cw.payload_view.pinned_module_refs),
        "audit_count": len(cw.payload_view.audit_only_pinned_refs),
        "gap_count": len(cw.payload_view.explicit_gaps_and_disclosures),
        "semantic_edge_count": len(cw.payload_view.handover_edges),
        "readback": "逐字段全等"}
    ctx13 = make_context(REG.M13_M12_PRINCIPAL, run_id=run_id,
                         correlation_id=correlation_id, trade_date=trade_date,
                         cutoff_at=cutoff_at, purpose=active_purpose)
    wr_version = derive_wr_request_version(
        service, cw_ref=cw_ref, trade_date=trade_date, cutoff_at=cutoff_at,
        context=ctx13)
    m13 = M13ReportService(
        pinned_read_port=service, formal_history_port=service,
        handover_port=service, write_port=service, stale_port=None,
        commit_guard_port=service, m12_principal=REG.M13_M12_PRINCIPAL,
        approved_templates=(REG.TEMPLATE,), slot_policy=REG.SLOT_POLICY,
        ap_r26_artifact_kind=REG.CW_ARTIFACT_KIND)
    generated = m13.generate_report(ReportGenerationRequest(
        context=M13RequestContext(
            run_id, correlation_id, REG.M13_PRINCIPAL, "M13", trade_date,
            cutoff_at, REG.READ_SEMANTICS, REG.EXECUTION_MODE),
        operation_kind=M13OperationKind.GENERATE_REPORT,
        report_type=ReportType.POST_MARKET_REVIEW.value,
        audience_view=AudienceView.INTERNAL_PREVIEW,
        template_id=REG.TEMPLATE_ID, template_version=REG.TEMPLATE_VERSION,
        schema_version=REG.TEMPLATE_SCHEMA_VERSION,
        pinned_result_set_ref=cw_ref, expected_plan_id=REG.PLAN_ID,
        expected_plan_version=REG.PLAN_VERSION,
        requested_report_version=wr_version, explicit_pinned_refs=None,
        persist_to_wr=persist_to_wr))
    artifact = generated.rendered_artifact
    document["wr_version"] = wr_version
    document["m13"] = {
        "gate": generated.report_gate_status.value,
        "wr_save_status": generated.wr_save_status.value,
        "approval_state": generated.approval_state.value,
        "publish_state": generated.publish_state.value,
        "draft_emitted": generated.draft_emitted,
        "final_html_bytes": len(artifact.html_bytes) if artifact else None,
        "html_sha256": (hashlib.sha256(artifact.html_bytes).hexdigest()
                        if artifact else None),
        "receipt": _jsonable(generated.wr_receipt),
        "error_codes": [c.value for c in generated.error_codes]}
    if artifact is not None and html_path is not None:
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_bytes(artifact.html_bytes)
        document["m13"]["html_path"] = str(html_path)
    if not persist_to_wr:
        # 翻门后 bytes 测算面：真实渲染长度/hash 报 Mira，不落 WR、
        # 不冒充 WR 正向（B4-14）。
        if artifact is None:
            failures.append("RENDER_NOT_EMITTED")
        after = side_effect_snapshot(repository, pgpassfile=pgpassfile)
        document["side_effects"] = check_side_effects(
            before, after, schema=schema,
            expected_new_assets=0 if assembled.execution_metadata
            .idempotent_reused else 1,
            forbid_wr_writes=True)
        document["not_run"] = [{"item": "formal_wr", "state": "NOT_RUN",
            "reason": "persist_to_wr=False 只测算，不保存 WR"}]
    elif generated.wr_save_status is SaveStatus.SAVED \
            and generated.report_version_record is not None:
        wr_ref = generated.report_version_record.report_pinned_version_ref
        wr = readback_wr(service, ctx13, wr_ref, response=generated,
                         cw_ref=cw_ref, cw_digest=cw.descriptor.content_digest)
        from core.contracts.m12 import AssetCategory, AuthorityClass
        core = {"category": AssetCategory.CORE_AUTHORITATIVE,
                "authority": AuthorityClass.CORE_AUTHORITATIVE_RESEARCH}
        document["wr"] = {"ref": wr_ref,
                          "digest": wr.descriptor.content_digest,
                          "readback": "descriptor/record/HTML/digest 逐面全等"}
        document["three_place"] = three_place_consistency(
            m02=read_pinned_checked(
                service, ctx14, bindings.m02_composite_ref, **core,
                producer="M02", kind="MARKET_ENVIRONMENT_COMPOSITE"),
            hard=read_pinned_checked(
                service, ctx14, bindings.hard_anchor_ref, **core,
                producer="M02", kind="EQUITY_DAILY_ANCHOR_SNAPSHOT"),
            m05=read_pinned_checked(
                service, ctx14, bindings.m05_ref, **core, producer="M05",
                kind="FIXED_CANDIDATE_SET"),
            cw=cw, wr_payload=wr.payload_view)
        after = side_effect_snapshot(repository, pgpassfile=pgpassfile)
        new = sum(not reused for reused in (
            assembled.execution_metadata.idempotent_reused,
            bool(generated.wr_receipt
                 and generated.wr_receipt.idempotent_reused)))
        document["side_effects"] = check_side_effects(
            before, after, schema=schema, expected_new_assets=new)
        document["run_summary"] = {
            "cw_ref": cw_ref, "cw_version": cw_version,
            "cw_digest": cw.descriptor.content_digest, "wr_ref": wr_ref,
            "wr_version": wr_version, "wr_digest": wr.descriptor.content_digest,
            "asset_delta": document["side_effects"]["asset_delta"],
            "cw_idempotent_reused":
                assembled.execution_metadata.idempotent_reused,
            "wr_idempotent_reused": bool(
                generated.wr_receipt and generated.wr_receipt.idempotent_reused)}
    else:
        failures.append("WR_NOT_SAVED")
        after = side_effect_snapshot(repository, pgpassfile=pgpassfile)
    document.update(status="BLOCKED" if failures else "COMPLETE",
                    failures=failures,
                    row_counts_and_budget={"before": _jsonable(before),
                                           "after": _jsonable(after)},
                    timings_seconds={"total": time.monotonic() - started})
    return _write(output_path, document)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="AlphaPilot 阶段4 M14+M13 内部预览装配根")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--correlation-id")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--html-output", type=Path)
    parser.add_argument("--schema", default=FORMAL_SCHEMA)
    parser.add_argument("--daily-manifest", type=Path,
                        help="按日钉版 manifest (AP-RECAP-DAILY-MANIFEST-v1)")
    parser.add_argument("--expected-manifest-sha256",
                        help="可选：核验 daily manifest 自身 SHA-256")
    parser.add_argument("--no-persist-wr", action="store_true",
                        help="翻门后真实 bytes 测算；硬门 False 时不绕门")
    args = parser.parse_args(argv)
    result = run_stage4(
        run_id=args.run_id, correlation_id=args.correlation_id,
        output_path=args.output, schema=args.schema,
        persist_to_wr=not args.no_persist_wr, html_path=args.html_output,
        daily_manifest_path=args.daily_manifest,
        expected_manifest_sha256=args.expected_manifest_sha256)
    print(json.dumps({k: result.get(k) for k in (
        "stage", "run_id", "status", "failures", "hard_gates")},
        ensure_ascii=False, sort_keys=True))
    return 0 if not result.get("failures") else 2


if __name__ == "__main__":
    sys.exit(main())
