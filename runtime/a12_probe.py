"""A12 正式对比组实跑探针（OPEN-M14-03 冻结后，Tony 2026-12-28 裁定）。

隔离环境：5434 alphapilot_m12 的 e2e_20261203_internal schema（共享
上游资产驻地；public/formal 零触碰，public 六项前后复核全零）。
基准资产现造：以 stage4 默认盘后 CW 载荷为共享面，recipe_parameters
显式声明 requested_return_unit=RATIO（M07 合同默认值），新自然键
经真实 M12Service.save_artifact 落隔离 CW；manifest/pinned/gaps
原样共享，不改 assembly_status（BLOCKED/WITHHELD 如实继承披露）。
实验：requested_return_unit RATIO->PCT 单参差异，经真实
M14WorkshopAssemblyService A12 正向路径落隔离实验 CW，零新 RW。
零替身、零 fallback；正式判定逐项输出，UB-09/18/15 恒 BLOCKED。
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from core.contracts.m05 import ArtifactStatus, SaveStatus
from core.contracts.m12 import (
    ArtifactSaveRequest, AssetCategory, AuthorityClass, CallerKind,
    ExecutionContext, ExecutionMode, OperationChannel,
    PinnedAssetReadRequest, SnapshotDomain, VerifiedCallerPrincipal,
    WritePortKind,
)
from core.contracts.m14 import (
    ApprovedA12ParamWhitelistPolicy, ApprovedRecipeDescriptor,
    ExplicitReusedPinnedRefBinding, M14_CW_ARTIFACT_KIND_AP_R26,
    M14DiagnosticCode as DC, M14ScopeTag, M14VerifiedCallerPrincipal,
    PostMarketAssemblyRequest, RecipeApprovalStatus, RecipeKind,
)
from engines.support_engine import m14_assembly
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.m14_assembly import (
    A12_APPROVED_PARAM_NAME, A12_APPROVED_WHITELIST_POLICY,
    M14WorkshopAssemblyService, compute_result_set_digest, freeze_parameters,
)
from engines.support_engine.stage4_identity import (
    result_set_version_from_payload)
from runtime import e2e_stage4_registry as REG
from runtime.e2e_stage1 import M12_CONNECT_PARAMS
from source_adapters.market import cmd_identity_postgres as identity
from source_adapters.market.m12_postgres import STAGE1_SHAPE, bootstrap_m12

SCHEMA = "e2e_20261203_internal"
TRADE_DATE = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 16, 0, tzinfo=timezone.utc)
EXP_PLAN = "A12_PARAM_COMPARE_EXP"
EXP2_PLAN = "A12_PARAM_COMPARE_EXP2"
BASELINE_VERSION = "r26-20261203-a12-baseline-v1"
EXP_VERSION = "a12-20261203-exp-v1"


def _principal() -> M14VerifiedCallerPrincipal:
    m12 = VerifiedCallerPrincipal(
        principal_id="M14", caller_kind=CallerKind.APP_WORKSHOP_RUNNER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.CW}),
        allowed_producer_modules=frozenset({"M14"}),
        allowed_artifact_kinds_by_module={
            "M14": frozenset({M14_CW_ARTIFACT_KIND_AP_R26})},
        allowed_read_asset_categories=frozenset({
            AssetCategory.CORE_AUTHORITATIVE,
            AssetCategory.APPLICATION_WORKSHOP}),
        allowed_plan_ids=frozenset({REG.PLAN_ID, EXP_PLAN, EXP2_PLAN}),
        allowed_formal_history_domains=frozenset(
            {SnapshotDomain.REGISTRY_LIVE_IDENTITY}))
    return M14VerifiedCallerPrincipal(
        m12_principal=m12, allowed_recipe_kinds=frozenset(RecipeKind),
        allowed_plan_ids=m12.allowed_plan_ids)


def _context(principal, plan_id, plan_version, run_id):
    m = principal.m12_principal
    return ExecutionContext(
        run_id, run_id, m, m.principal_id, m.caller_kind,
        ExecutionMode.PRODUCTION_LOCAL, TRADE_DATE, CUTOFF,
        REG.READ_SEMANTICS, "A12_OPEN_M14_03_FORMAL_RUN",
        plan_id, plan_version)


def _read_cw(service, principal, ref, plan_id, plan_version, run_id):
    return service.read_pinned_asset(PinnedAssetReadRequest(
        _context(principal, plan_id, plan_version, run_id),
        OperationChannel.READ_PINNED, ref,
        AssetCategory.APPLICATION_WORKSHOP,
        AuthorityClass.WORKSHOP_APPLICATION_STUDY, "M14",
        M14_CW_ARTIFACT_KIND_AP_R26, plan_id, plan_version))


def _asset_counts() -> dict[str, int]:
    conn = identity.admin_connection("alphapilot_m12")
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT asset_category, count(*) FROM {SCHEMA}.m12_assets "
            "GROUP BY 1 ORDER BY 1")
        return {r[0]: int(r[1]) for r in cur.fetchall()}
    finally:
        conn.close()


def _stage4_cw_ref() -> str:
    conn = identity.admin_connection("alphapilot_m12")
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT pinned_version_ref FROM {SCHEMA}.m12_assets "
            "WHERE producer_module='M14' AND plan_id=%s "
            "AND scope_tag='DEFAULT_POST_MARKET_RECIPE' "
            "ORDER BY persisted_at",
            (REG.PLAN_ID,))
        rows = [r[0] for r in cur.fetchall()]
        if not rows:
            raise RuntimeError("stage4 CW 资产不存在")
        # 最早一条为 stage4 原始 CW；A12 基准现造资产在后，幂等重跑
        # 不误认基准为 stage4 源。
        return rows[0]
    finally:
        conn.close()


def _recipe(plan_id=EXP_PLAN, baseline_plan=REG.PLAN_ID,
            policy=A12_APPROVED_WHITELIST_POLICY):
    return ApprovedRecipeDescriptor(
        plan_id=plan_id, plan_version="v0.1",
        recipe_kind=RecipeKind.A12_PARAM_COMPARE,
        scope_tag=M14ScopeTag.A12_PARAM_COMPARE_EXPERIMENT,
        approval_status=RecipeApprovalStatus.APPROVED,
        slot_criticality_list_approved=True,
        declared_capability_versions=REG.CAPABILITY_VERSIONS,
        declared_nodes=REG.CORE_NODES, a12_whitelist_policy=policy,
        a12_baseline_plan_id=baseline_plan,
        a12_baseline_plan_version="v0.1")


def _request(principal, baseline_ref, reused, params, *,
             plan_id=EXP_PLAN, persist=False, version=EXP_VERSION):
    return PostMarketAssemblyRequest(
        run_id=f"run-a12-{version}", correlation_id=f"corr-a12-{version}",
        verified_caller_principal=principal, declared_caller_id="M14",
        execution_mode=ExecutionMode.PRODUCTION_LOCAL,
        trade_date=TRADE_DATE, cutoff_at=CUTOFF,
        read_semantics=REG.READ_SEMANTICS,
        purpose="A12_OPEN_M14_03_FORMAL_RUN", plan_id=plan_id,
        plan_version="v0.1", result_set_version=version,
        rs05_snapshot_versions=(
            (SnapshotDomain.REGISTRY_LIVE_IDENTITY,
             REG.RS05_SNAPSHOT_VERSION),),
        reused_pinned_refs=tuple(reused), recipe_parameters=params,
        filter_rationale_refs=("A12:OPEN-M14-03:REQUESTED_RETURN_UNIT:v1",),
        persist_to_cw=persist,
        baseline_pinned_result_set_ref=baseline_ref,
        a12_declared_varied_param_name=A12_APPROVED_PARAM_NAME)


def run_a12() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str) -> bool:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        return bool(ok)

    public_before = identity.public_counts()
    check("public_six_zero_before",
          all(v == 0 for v in public_before.values()), str(public_before))
    check("open_m14_03_frozen",
          m14_assembly.OPEN_M14_03_A12_WHITELIST_FROZEN is True
          and A12_APPROVED_WHITELIST_POLICY.allowed_params[0]
          .value_domain.allowed_enum_values == ("RATIO", "PCT"),
          "whitelist only requested_return_unit {RATIO,PCT}")

    repo = bootstrap_m12(schema=SCHEMA, shape=STAGE1_SHAPE,
                         **M12_CONNECT_PARAMS)
    service = M12Service(repo)
    principal = _principal()

    # --- 基准资产隔离现造 ---------------------------------------------
    stage4_ref = _stage4_cw_ref()
    src = _read_cw(service, principal, stage4_ref, REG.PLAN_ID,
                   REG.PLAN_VERSION, "run-a12-src-read")
    check("stage4_cw_readback",
          src.read_status is ArtifactStatus.COMPLETE
          and src.payload_view is not None,
          f"ref={stage4_ref} status={src.read_status}")
    src_payload, src_desc = src.payload_view, src.descriptor
    global CUTOFF
    CUTOFF = src_payload.cutoff_at
    baseline_params = {**dict(src_payload.recipe_parameters),
                       A12_APPROVED_PARAM_NAME: "RATIO"}
    baseline_payload = replace(
        src_payload, result_set_version="derived-pending",
        recipe_parameters=freeze_parameters(baseline_params),
        content_digest="")
    baseline_version = result_set_version_from_payload(baseline_payload)
    baseline_payload = replace(baseline_payload,
                               result_set_version=baseline_version)
    baseline_payload = replace(
        baseline_payload,
        content_digest=compute_result_set_digest(baseline_payload))
    counts_before_baseline = _asset_counts()
    receipt = service.save_artifact(ArtifactSaveRequest(
        context=_context(principal, REG.PLAN_ID, REG.PLAN_VERSION,
                         "run-a12-baseline-save"),
        operation_channel=OperationChannel.CW_SAVE,
        target_write_port=WritePortKind.CW,
        asset_category=AssetCategory.APPLICATION_WORKSHOP,
        authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
        producer_module="M14", artifact_kind=M14_CW_ARTIFACT_KIND_AP_R26,
        natural_version_key=baseline_version,
        subject_ref=src_desc.subject_ref, trade_date=TRADE_DATE,
        cutoff_at=src_payload.cutoff_at,
        read_semantics=REG.READ_SEMANTICS,
        contract_version=src_desc.contract_version,
        rule_version=src_desc.rule_version,
        digest_schema_version=src_desc.digest_schema_version,
        content_digest=baseline_payload.content_digest,
        artifact_status=baseline_payload.assembly_status,
        digest_publish_eligibility=baseline_payload
        .digest_publish_eligibility,
        payload_envelope=baseline_payload,
        evidence_refs=tuple(src_desc.evidence_refs),
        upstream_pinned_refs=tuple(src_desc.upstream_pinned_refs),
        handover_edges=(), scope_version=None, parent_version_ref=None,
        parameter_version=None,
        limitations_and_open_disclosures=tuple(sorted({
            *src_desc.limitations_and_open_disclosures,
            "A12_BASELINE_ISOLATED_FRESH_BUILD_20261228"})),
        plan_id=REG.PLAN_ID, plan_version=REG.PLAN_VERSION,
        scope_tag=M14ScopeTag.DEFAULT_POST_MARKET_RECIPE.value,
        filter_rationale_refs=tuple(src_payload.filter_rationale_refs),
        pool_change_refs=(), report_type=None, template_version=None,
        referenced_pinned_versions=(), approval_state=None,
        stale_flag=None, human_confirmation_refs=(),
        target_scope_key=src_desc.target_scope_key,
        contains_formal_state_mutation_intent=False))
    check("baseline_fresh_build_saved",
          receipt.save_status is SaveStatus.SAVED
          and receipt.echoed_content_digest
          == baseline_payload.content_digest,
          f"ref={receipt.pinned_version_ref} "
          f"idempotent_reused={receipt.idempotent_reused} "
          f"assembly={baseline_payload.assembly_status.value} "
          f"eligibility={baseline_payload.digest_publish_eligibility.value}")
    baseline_ref = receipt.pinned_version_ref
    base_read = _read_cw(service, principal, baseline_ref, REG.PLAN_ID,
                         REG.PLAN_VERSION, "run-a12-baseline-read")
    check("baseline_readback_params",
          base_read.read_status is ArtifactStatus.COMPLETE
          and dict(base_read.payload_view.recipe_parameters)
          == baseline_params
          and base_read.payload_view.content_digest
          == baseline_payload.content_digest,
          f"params={dict(base_read.payload_view.recipe_parameters) if base_read.payload_view else None} "
          f"diag={[(d.code, d.message) for d in base_read.diagnostics]}")

    exp_params = {**baseline_params, A12_APPROVED_PARAM_NAME: "PCT"}
    exp_version = result_set_version_from_payload(replace(
        baseline_payload, plan_id=EXP_PLAN,
        recipe_kind=RecipeKind.A12_PARAM_COMPARE,
        scope_tag=M14ScopeTag.A12_PARAM_COMPARE_EXPERIMENT,
        recipe_parameters=freeze_parameters(exp_params),
        filter_rationale_refs=("A12:OPEN-M14-03:REQUESTED_RETURN_UNIT:v1",)))
    reused = [ExplicitReusedPinnedRefBinding(
        p.node_id, p.target_scope_key, p.pinned_version_ref)
        for p in baseline_payload.pinned_module_refs]
    m14 = M14WorkshopAssemblyService(
        pinned_read_port=service, formal_history_port=service,
        handover_port=service, write_port=service, delegated_port=None)

    # --- 实验正向（落隔离 CW） -----------------------------------------
    counts_before_exp = _asset_counts()
    resp = m14.assemble_post_market_review(
        request=_request(principal, baseline_ref, reused, exp_params,
                         persist=True, version=exp_version),
        approved_recipe=_recipe())
    counts_after_exp = _asset_counts()
    rs = resp.result_set
    binding = rs.a12_comparison_binding if rs else None
    check("experiment_saved_isolated_cw",
          resp.cw_save_status is SaveStatus.SAVED
          and resp.delivery_ref.pinned_result_set_ref is not None
          and resp.delivery_ref.cw_saved_readable
          and not resp.delivery_ref.m13_handoff_ready,
          f"ref={resp.delivery_ref.pinned_result_set_ref} "
          f"assembly={resp.assembly_status.value} "
          f"eligibility={resp.publish_eligibility.value} "
          f"errors={[c.value for c in resp.error_codes]} "
          f"save_diags={[(d.code, d.field, d.message[:200]) for d in resp.execution_metadata.save_diagnostics[:5]]} save_diag_count={len(resp.execution_metadata.save_diagnostics)}")
    check("binding_single_param_ratio_to_pct",
          binding is not None
          and binding.single_varied_param_name == A12_APPROVED_PARAM_NAME
          and binding.baseline_param_value == "RATIO"
          and binding.experiment_param_value == "PCT"
          and binding.baseline_pinned_result_set_ref == baseline_ref
          and binding.baseline_verified_saved_digest
          == baseline_payload.content_digest
          and binding.shared_capability_versions_verified
          and binding.shared_pinned_refs_exact_match_verified
          and binding.zero_new_rw_execution_verified
          and binding.core_and_baseline_unmutated_verified,
          f"binding={binding}")
    check("experiment_digest_and_shared_manifest",
          rs is not None
          and compute_result_set_digest(rs) == rs.content_digest
          and len(rs.result_set_manifest)
          == len(baseline_payload.result_set_manifest)
          and {(p.node_id, p.target_scope_key, p.pinned_version_ref)
               for p in rs.pinned_module_refs}
          == {(p.node_id, p.target_scope_key, p.pinned_version_ref)
              for p in baseline_payload.pinned_module_refs}
          and dict(rs.recipe_parameters) == exp_params,
          f"manifest={len(rs.result_set_manifest) if rs else None} "
          f"pinned={len(rs.pinned_module_refs) if rs else None}")
    rw_delta = (counts_after_exp.get("CORE_AUTHORITATIVE", 0)
                - counts_before_exp.get("CORE_AUTHORITATIVE", 0))
    cw_delta = (counts_after_exp.get("APPLICATION_WORKSHOP", 0)
                - counts_before_exp.get("APPLICATION_WORKSHOP", 0))
    check("zero_new_rw",
          rw_delta == 0 and cw_delta in (0, 1),
          f"counts_before={counts_before_exp} "
          f"counts_after={counts_after_exp} rw_delta={rw_delta} "
          f"cw_delta={cw_delta} idempotent_reused="
          f"{resp.execution_metadata.idempotent_reused}")
    exp_ref = resp.delivery_ref.pinned_result_set_ref
    exp_read = _read_cw(service, principal, exp_ref, EXP_PLAN, "v0.1",
                        "run-a12-exp-read")
    check("experiment_readback",
          exp_read.read_status is ArtifactStatus.COMPLETE
          and exp_read.payload_view.content_digest == rs.content_digest
          and exp_read.payload_view.a12_comparison_binding == binding
          and exp_read.descriptor.scope_tag
          == M14ScopeTag.A12_PARAM_COMPARE_EXPERIMENT.value,
          f"scope_tag={exp_read.descriptor.scope_tag if exp_read.descriptor else None} diag={[(d.code,d.message) for d in exp_read.diagnostics]} resp_errors={[c.value for c in resp.error_codes]}")

    # --- 反例组（persist=False，零落盘） --------------------------------
    def negative(name, req, recipe, code, status=ArtifactStatus.BLOCKED):
        r = m14.assemble_post_market_review(request=req,
                                            approved_recipe=recipe)
        return check(name,
                     r.assembly_status is status and code in r.error_codes
                     and r.cw_save_status is SaveStatus.NOT_ATTEMPTED
                     and not r.delivery_ref.m13_handoff_ready,
                     f"status={r.assembly_status.value} "
                     f"errors={[c.value for c in r.error_codes]}")

    negative("negative_diff_zero",
             _request(principal, baseline_ref, reused, baseline_params,
                      version="a12-neg-diff0-v1"),
             _recipe(), DC.M14_INVALID_A12_PARAM_SPEC)
    negative("negative_diff_two",
             _request(principal, baseline_ref, reused,
                      {**exp_params, "recipe_digest": "0" * 64},
                      version="a12-neg-diff2-v1"),
             _recipe(), DC.M14_INVALID_A12_PARAM_SPEC)
    negative("negative_shared_omission",
             _request(principal, baseline_ref, reused[:-1], exp_params,
                      version="a12-neg-shared-v1"),
             _recipe(), DC.M14_A12_SHARED_REUSE_OR_VERSION_MISMATCH)
    anchor_mismatch = replace(
        _request(principal, baseline_ref, reused, exp_params,
                 version="a12-neg-anchor-v1"),
        rs05_snapshot_versions=((SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                 REG.RS05_SNAPSHOT_VERSION + "-mismatch"),))
    negative("negative_rs05_anchor_version_mismatch",
             anchor_mismatch, _recipe(),
             DC.M14_A12_SHARED_REUSE_OR_VERSION_MISMATCH)
    negative("negative_experiment_as_baseline",
             _request(principal, exp_ref, reused,
                      {**baseline_params}, plan_id=EXP2_PLAN,
                      version="a12-neg-expbase-v1"),
             _recipe(plan_id=EXP2_PLAN, baseline_plan=EXP_PLAN),
             DC.M14_A12_BASELINE_UNSAVED_OR_INVALID)
    negative("negative_baseline_not_found",
             _request(principal,
                      "m12:APPLICATION_WORKSHOP:M14:"
                      "AP_R26_POST_MARKET_RESULT_SET:a12-no-such-v1",
                      reused, exp_params, version="a12-neg-nobase-v1"),
             _recipe(), DC.M14_A12_BASELINE_UNSAVED_OR_INVALID)
    negative("negative_unfrozen_policy",
             _request(principal, baseline_ref, reused, exp_params,
                      version="a12-neg-unfrozen-v1"),
             _recipe(policy=ApprovedA12ParamWhitelistPolicy()),
             DC.M14_INVALID_A12_PARAM_SPEC)
    negative("negative_value_outside_enum",
             _request(principal, baseline_ref, reused,
                      {**baseline_params,
                       A12_APPROVED_PARAM_NAME: "BPS"},
                      version="a12-neg-bps-v1"),
             _recipe(), DC.M14_INVALID_A12_PARAM_SPEC)

    public_after = identity.public_counts()
    check("public_six_zero_after",
          all(v == 0 for v in public_after.values()), str(public_after))

    ok = all(c["ok"] for c in checks)
    return {
        "ok": ok,
        "probe": "runtime/a12_probe.py",
        "open_id": "OPEN-M14-03",
        "frozen_by": "Tony 2026-12-28 09:20 主聊明文",
        "whitelist": {"param": A12_APPROVED_PARAM_NAME,
                      "enum": ["RATIO", "PCT"]},
        "schema": SCHEMA,
        "stage4_cw_ref": stage4_ref,
        "baseline": {
            "ref": baseline_ref, "version": baseline_version,
            "digest": baseline_payload.content_digest,
            "params": baseline_params,
            "assembly_status": baseline_payload.assembly_status.value,
            "digest_publish_eligibility": baseline_payload
            .digest_publish_eligibility.value,
            "fresh_build": "stage4 CW 共享面 + requested_return_unit="
                           "RATIO 显式声明，新自然键落隔离 CW",
            "idempotent_reused": receipt.idempotent_reused,
        },
        "experiment": {
            "ref": exp_ref, "version": exp_version,
            "digest": rs.content_digest if rs else None,
            "params": exp_params,
            "assembly_status": resp.assembly_status.value,
            "publish_eligibility": resp.publish_eligibility.value,
            "cw_save_status": resp.cw_save_status.value,
            "m13_handoff_ready": resp.delivery_ref.m13_handoff_ready,
            "idempotent_reused": resp.execution_metadata
            .idempotent_reused,
        },
        "asset_counts": {
            "before_baseline": counts_before_baseline,
            "before_experiment": counts_before_exp,
            "after_experiment": counts_after_exp,
        },
        "public_counts_before": public_before,
        "public_counts_after": public_after,
        "checks": checks,
        "ub_blocked": ["UB-09", "UB-18", "UB-15"],
        "formal_verdict": ("EXECUTION_COMPLETE_PENDING_MIRA_AND_"
                           "INDEPENDENT_REVIEW" if ok else "FAILED"),
        "disclosures": [
            "基准 assembly_status=BLOCKED/WITHHELD 系 stage4 真实状态"
            "（M08 阻断）如实继承，实验同态；A12 判定对象为单参对比"
            "机制（差异/共享/零新RW/隔离落盘/绑定），不冒充业务完整。",
            "未冻结整体、未首单；UB-09/18/15 恒 BLOCKED。",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    result = run_a12()
    for c in result["checks"]:
        print(f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}: {c['detail']}")
    print(f"A12 ok={result['ok']} verdict={result['formal_verdict']}")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2,
                       sort_keys=True) + "\n", encoding="utf-8")
        print(f"evidence={args.output}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
