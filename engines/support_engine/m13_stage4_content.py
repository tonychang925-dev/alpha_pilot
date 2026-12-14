"""AlphaPilot 阶段4 M13 内容抽取纯模块（子包 D-content）。

只做已核验 DTO 到 structured_payload 纯字典的字段抽取：不读库、不写库、
不核交接边、不判定受限准入、不渲染、不生成披露人话。字段逐项依据
``stage4-field-extraction-20261214.md`` 第三节，签名依据接口确认件包 D。

通用纪律：

- ``Decimal`` 先 ``str(value)`` 保留原值标度，``float`` 一律拒绝；
  DTO 中已是 ``str`` 的比率原样保留，不解析、不重格式化。
- ``int`` / ``bool`` 认 exact 类型，枚举取 ``.value``，日期时间取
  ``isoformat()``；DTO 字段为 ``None`` 时键仍出，值保留 ``None``。
- 行级 ``diagnostic_codes`` 保留 DTO 原序与重复；大体量同码面用键排序
  的 ``diagnostic_code_counts``。诊断 message/field/key 不入抽取面，
  真源仍在 pinned 资产。
- 样本计数（768/772 等）不硬编码为判据；行数由入参实长派生。
- ``AssetDescriptor`` 本身没有 ``save_status`` / ``publish_eligibility``
  两字段（只有 ``digest_publish_eligibility``）：公共面的这两键取自
  ``VerifiedSlotAsset.verification``，并与 ``record`` 同名字段核一致，
  不从 descriptor 猜填。

包 A 登记与合同形状已由 Mira 7686719373 确认，
``build_stage4_sections`` / ``build_stage4_disclosures`` 已按登记表
人话/tier/固定披露/摘要落码；数值只引已核 DTO，CROSS_LAYER_SYNTHESIS
不出。仍明示的载体缺口：
- RS-05 的 ``coverage_status`` 与 ``content_digest`` 在
  ``FormalHistorySnapshotEnvelope`` 和 ``FullMarketLiveAnchorProjection``
  上都不暴露（只在库行/审计面）。``extract_rs05`` 两键如实出 ``None``
  并在 ``envelope_unavailable_fields`` 明示，不重算、不伪造；若报告必须
  带两值，须先扩 envelope/projection 载体。
- 硬锚抽取入参只有 descriptor 与 payload，没有 save_status 载体，故
  不出 ``save_status`` 键；SAVED 核验归调用方准入谓词。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping

from core.contracts.m02 import EquityDailyAnchorSnapshot, MarketEnvironmentComposite
from core.contracts.m05 import (
    ArtifactStatus,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
)
from core.contracts.m06 import IndustryLogicEvaluationResult
from core.contracts.m07 import MarketRecognitionResult
from core.contracts.m08 import MainlineAdjudicationBatchResult
from core.contracts.m12 import AssetDescriptor, FormalHistorySnapshotEnvelope
from core.contracts.m13 import (
    AudienceView,
    DisclosureItem,
    DisclosureTier,
    EpistemicLayer,
    ReportSectionBlock,
    SectionDomain,
    SlotVerificationRecord,
    SlotVerificationVerdict,
    StatementCategory,
)
from core.contracts.m14 import (
    AssemblyNodeExecutionRecord,
    FullMarketLiveAnchorProjection,
    M14DiagnosticCode,
    PostMarketReviewResultSet,
)
from runtime import e2e_stage4_registry as registry

# B4-05 补批窄例外：受限硬锚只认这一只股票，不扩到其他 PARTIAL/WITHHELD。
HARD_ANCHOR_STOCK_ID = "000001.SZ"

_RS05_RECORD_KEYS = frozenset({
    "mainline_id", "root_id", "mainline_name", "identity_status", "is_live",
    "record_source", "is_confirmed", "is_cmd_effective", "cmd_applied_at",
    "attestation_id", "attested_at", "member_set_sha256", "valid_from",
    "valid_to",
})


@dataclass(frozen=True)
class VerifiedSlotAsset:
    """调用方已完成 pinned 读、绑定核与交接边核的单槽资产。

    本模块只核抽取所需的形状自洽（exact payload 类型、ref/digest/target
    三方一致），不重复准入判定，也不读 ``verification_verdict`` 下结论。
    """

    node_id: str
    slot_id: str
    target_scope_key: str
    descriptor: AssetDescriptor
    payload: Any
    record: AssemblyNodeExecutionRecord
    verification: SlotVerificationRecord


def _plain(value: Any) -> Any:
    """DTO 标量/容器到纯 JSON 形；float 与未知类型 fail-closed。"""
    if value is None or type(value) is bool or type(value) is int:
        return value
    if isinstance(value, Enum):
        return _plain(value.value)
    if type(value) is str:
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError(f"structured payload key must be str: {key!r}")
            out[key] = _plain(item)
        return out
    raise ValueError(
        f"value is not extractable as plain payload "
        f"(float and unlisted types are forbidden): {type(value).__name__}")


def _pick(obj: Any, *names: str) -> dict[str, Any]:
    return {name: _plain(getattr(obj, name)) for name in names}


def _diagnostic_codes(diagnostics: Any) -> list[str]:
    codes: list[str] = []
    for diagnostic in diagnostics:
        code = diagnostic.code
        if isinstance(code, Enum):
            code = code.value
        if type(code) is not str or not code:
            raise ValueError(f"diagnostic code must be a non-empty str: {code!r}")
        codes.append(code)
    return codes


def _diagnostic_code_counts(diagnostics: Any) -> dict[str, int]:
    return dict(sorted(Counter(_diagnostic_codes(diagnostics)).items()))


def _counts(values: Any) -> dict[str, int]:
    return dict(sorted(Counter(values).items()))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _validate_asset(asset: VerifiedSlotAsset, payload_type: type) -> Any:
    _require(type(asset) is VerifiedSlotAsset, "asset must be VerifiedSlotAsset")
    _require(type(asset.payload) is payload_type,
             f"payload must be exact {payload_type.__name__}, "
             f"got {type(asset.payload).__name__}")
    descriptor = asset.descriptor
    _require(asset.target_scope_key == descriptor.target_scope_key,
             "target_scope_key does not match descriptor")
    _require(asset.record.node_id == asset.node_id
             and asset.record.slot_id == asset.slot_id
             and asset.record.target_scope_key == asset.target_scope_key,
             "assembly record identity does not match slot asset")
    _require(asset.verification.slot_id == asset.slot_id,
             "verification slot_id does not match slot asset")
    _require(asset.verification.target_scope_key in (None, asset.target_scope_key),
             "verification target_scope_key does not match slot asset")
    for label, ref in (("record", asset.record.pinned_version_ref),
                       ("verification.requested", asset.verification.requested_ref),
                       ("verification.echoed", asset.verification.echoed_ref)):
        _require(ref is None or ref == descriptor.pinned_version_ref,
                 f"{label} ref does not match descriptor pinned_version_ref")
    for label, digest in (
            ("payload", asset.payload.content_digest),
            ("record", asset.record.upstream_content_digest),
            ("verification.expected", asset.verification.ap_r26_expected_digest),
            ("verification.upstream", asset.verification.upstream_content_digest)):
        _require(digest is None or digest == descriptor.content_digest,
                 f"{label} digest does not match descriptor content_digest")
    return asset.payload


def _save_status(asset: VerifiedSlotAsset) -> str:
    status = asset.verification.save_status
    _require(status is not None, "verified slot asset has no save_status")
    _require(asset.record.rw_save_status is status,
             "record rw_save_status does not match verification save_status")
    return status.value


def _publish_eligibility(asset: VerifiedSlotAsset) -> str:
    eligibility = asset.verification.upstream_publish_eligibility
    _require(eligibility is not None,
             "verified slot asset has no upstream_publish_eligibility")
    _require(asset.record.upstream_publish_eligibility in (None, eligibility),
             "record publish eligibility does not match verification")
    return eligibility.value


def _public_face(asset: VerifiedSlotAsset) -> dict[str, Any]:
    descriptor = asset.descriptor
    return {
        "pinned_version_ref": descriptor.pinned_version_ref,
        "content_digest": descriptor.content_digest,
        "artifact_status": descriptor.artifact_status.value,
        "publish_eligibility": _publish_eligibility(asset),
        "target_scope_key": descriptor.target_scope_key,
        "scope_version": descriptor.scope_version,
    }


def _single_face(asset: VerifiedSlotAsset) -> dict[str, Any]:
    return {
        "node_id": asset.node_id,
        "slot_id": asset.slot_id,
        **_public_face(asset),
        "save_status": _save_status(asset),
        "contract_version": asset.descriptor.contract_version,
        "rule_version": asset.descriptor.rule_version,
    }


def _limitations(descriptor: AssetDescriptor) -> list[str]:
    return _plain(descriptor.limitations_and_open_disclosures)


def extract_m02_composite(asset: VerifiedSlotAsset) -> dict[str, Any]:
    """M02 复合一区块面；provenance 不入，e01 fields 保持 DTO 原序。"""
    payload = _validate_asset(asset, MarketEnvironmentComposite)
    e01, e02, e05, e08 = payload.e01, payload.e02, payload.e05, payload.e08
    return {
        **_single_face(asset),
        **_pick(payload, "trade_date", "cutoff_at", "composite_status",
                "result_usage"),
        "diagnostic_code_counts": _diagnostic_code_counts(payload.diagnostics),
        "limitations": _limitations(asset.descriptor),
        "e01": {
            **_pick(e01, "status", "input_quality", "ma20_status"),
            "diagnostic_code_counts": _diagnostic_code_counts(e01.diagnostics),
            "fields": [
                _pick(field, "index_id", "field_name", "value", "unit",
                      "status", "reason")
                for field in e01.f01_fields
            ],
        },
        "e02": {
            **_pick(e02, "status", "input_quality", "scope_complete",
                    "advance_count", "decline_count", "flat_count",
                    "known_count", "unknown_count", "total_count",
                    "advance_ratio", "coverage", "shared_breadth_snapshot_id"),
            "diagnostic_code_counts": _diagnostic_code_counts(e02.diagnostics),
        },
        "e05": {
            **_pick(e05, "status", "input_quality", "scope_complete",
                    "big_loss_threshold_pct", "big_loss_count", "known_count",
                    "total_count", "coverage", "shared_breadth_snapshot_id",
                    "loss_effect_ratio", "loss_effect_ratio_status"),
            "diagnostic_code_counts": _diagnostic_code_counts(e05.diagnostics),
        },
        "e08": {
            # tushare_large_net_total_yuan 是 Tushare 大单净额，绝不改称主力净流入。
            **_pick(e08, "status", "input_quality", "scope_complete",
                    "tushare_large_net_total_yuan", "tushare_valid_stock_count",
                    "tushare_missing_stock_count",
                    "tushare_excluded_post_cutoff_count",
                    "tushare_scope_missing_stock_count",
                    "tushare_source_versions", "tushare_available_at_min",
                    "tushare_available_at_max", "tushare_input_snapshot_ref",
                    "f10_status", "index_turnover_status",
                    "stock_agg_turnover_status", "capital_confluence_status"),
            "diagnostic_code_counts": _diagnostic_code_counts(e08.diagnostics),
        },
        "deferred_gaps": [
            _pick(gap, "capability_id", "business_importance", "phase1a_scope",
                  "sub_result_status", "reason_code", "disclosure_note")
            for gap in payload.deferred_gaps
        ],
        "ext_references": [
            {
                **_pick(ref, "capability_id", "status",
                        "client_disclosable_kpis"),
                "diagnostic_code_counts": _diagnostic_code_counts(
                    ref.diagnostics),
            }
            for ref in payload.ext_references
        ],
    }


def extract_hard_anchor(
    *, descriptor: AssetDescriptor, payload: EquityDailyAnchorSnapshot,
) -> dict[str, Any]:
    """B4-05 受限硬锚面：仅 000001.SZ，limitations 原样，不宣称正式消费。

    准入（INTERNAL_PREVIEW、SAVED、绑定/digest 全核）归调用方谓词；这里
    只封闭认股票与 descriptor/payload 自洽，并明示受限披露与 PA4 窄例外。
    """
    _require(type(payload) is EquityDailyAnchorSnapshot,
             "payload must be exact EquityDailyAnchorSnapshot")
    _require(payload.stock_id == HARD_ANCHOR_STOCK_ID,
             f"restricted hard anchor is only {HARD_ANCHOR_STOCK_ID}, "
             f"got {payload.stock_id!r}")
    _require(descriptor.target_scope_key == payload.stock_id,
             "hard anchor descriptor target does not match stock_id")
    _require(descriptor.artifact_kind == payload.artifact_kind,
             "hard anchor descriptor kind does not match payload")
    _require(descriptor.content_digest == payload.content_digest,
             "hard anchor descriptor digest does not match payload")
    return {
        "restricted_disclosure": True,
        "pa4_restricted_disclosure_exception": True,
        "audience_scope": AudienceView.INTERNAL_PREVIEW.value,
        "pinned_version_ref": descriptor.pinned_version_ref,
        "content_digest": descriptor.content_digest,
        "target_scope_key": descriptor.target_scope_key,
        "scope_version": descriptor.scope_version,
        "subject_ref": descriptor.subject_ref,
        **_pick(payload, "artifact_kind", "trade_date", "cutoff_at",
                "stock_id", "stock_name", "open", "high", "low", "close",
                "pre_close", "pct_chg", "volume_shou", "amount_yuan",
                "source", "read_source", "read_quality", "read_semantics",
                "source_created_at", "source_updated_at", "contract_version",
                "rule_version", "artifact_status", "digest_publish_eligibility",
                "publish_eligibility", "digest_schema_version"),
        "diagnostic_codes": _diagnostic_codes(payload.diagnostics),
        "limitations": _limitations(descriptor),
    }


def _snapshot_identity(identity: Any) -> dict[str, Any]:
    return _pick(identity, "snapshot_kind", "snapshot_id", "hash_spec_name",
                 "row_count", "content_hash", "database_identity",
                 "read_semantics", "binding_annotation")


def extract_m05(asset: VerifiedSlotAsset) -> dict[str, Any]:
    """M05 一区块面：全集 U 与分区按 DTO 实长，skipped 显式成记录。"""
    payload = _validate_asset(asset, FixedCandidateSet)
    candidates = payload.candidates
    eligible = [c for c in candidates
                if c.downstream_dispatch_eligibility
                is DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION]
    skipped = sorted(
        (c for c in candidates
         if c.downstream_dispatch_eligibility
         is DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING),
        key=lambda c: c.representative_root_id)
    mapped = sum(len(c.aggregation_evidence.raw_hotspot_refs)
                 for c in candidates)
    unmapped = len(payload.unmapped_hotspots)
    directory = payload.directory_view
    return {
        **_single_face(asset),
        **_pick(payload, "candidate_set_version", "hotspot_batch_id"),
        "candidate_count": len(candidates),
        "partition_counts": _counts(
            f"{c.identity_classification.value}|"
            f"{c.downstream_dispatch_eligibility.value}" for c in candidates),
        "eligible_count": len(eligible),
        "skipped_live_existing_count": len(skipped),
        "mapped_raw_hotspot_ref_count": mapped,
        "unmapped_hotspot_count": unmapped,
        # 派生数，不是 DTO 字段；派生式随值明示。
        "hotspot_total_derived": mapped + unmapped,
        "hotspot_total_derived_formula":
            "mapped_raw_hotspot_ref_count+unmapped_hotspot_count",
        "diagnostic_code_counts": _diagnostic_code_counts(payload.diagnostics),
        "limitations": _limitations(asset.descriptor),
        "directory": None if directory is None else {
            "catalog": _snapshot_identity(directory.catalog),
            "taxonomy": _snapshot_identity(directory.taxonomy),
        },
        "skipped_records": [
            _pick(c, "representative_root_id", "member_root_ids",
                  "identity_classification", "downstream_dispatch_eligibility",
                  "resolved_mainline_id")
            for c in skipped
        ],
    }


def _aggregate(
    assets: tuple[VerifiedSlotAsset, ...],
    payload_type: type,
    row_builder: Any,
) -> dict[str, Any]:
    """一槽一区块聚合：按 target 升序、全量行、同码 limitations 聚合。

    contract/rule/save 逐字段实测：全集一致放区块级（行内不出），
    不一致时区块级该键为 None 且逐行出真值，禁假设一致。
    """
    _require(type(assets) is tuple and bool(assets),
             "aggregate assets must be a non-empty tuple")
    payloads = [_validate_asset(asset, payload_type) for asset in assets]
    node_ids = {asset.node_id for asset in assets}
    slot_ids = {asset.slot_id for asset in assets}
    _require(len(node_ids) == 1 and len(slot_ids) == 1,
             "aggregate assets must share one node_id and one slot_id")
    targets = [asset.target_scope_key for asset in assets]
    _require(len(set(targets)) == len(targets),
             "aggregate target_scope_key values must be unique")
    order = sorted(range(len(assets)), key=lambda i: targets[i])
    ordered = [(assets[i], payloads[i]) for i in order]

    version_faces = {
        "contract_version": [a.descriptor.contract_version for a, _ in ordered],
        "rule_version": [a.descriptor.rule_version for a, _ in ordered],
        "save_status": [_save_status(a) for a, _ in ordered],
    }
    common = {name: values[0] if len(set(values)) == 1 else None
              for name, values in version_faces.items()}

    rows = []
    for index, (asset, payload) in enumerate(ordered):
        row = row_builder(asset, payload)
        for name, values in version_faces.items():
            if common[name] is None:
                row[name] = values[index]
        rows.append(row)

    by_limitations: dict[tuple[str, ...], list[str]] = {}
    for asset, _ in ordered:
        key = tuple(asset.descriptor.limitations_and_open_disclosures)
        by_limitations.setdefault(key, []).append(asset.target_scope_key)
    return {
        "node_id": ordered[0][0].node_id,
        "slot_id": ordered[0][0].slot_id,
        **common,
        "row_count": len(rows),
        "status_counts": _counts(
            a.descriptor.artifact_status.value for a, _ in ordered),
        "source_pinned_refs": [a.descriptor.pinned_version_ref
                               for a, _ in ordered],
        "limitations_by_exact_set": [
            {"limitations": list(limitations),
             "target_scope_keys": sorted(target_keys)}
            for limitations, target_keys in sorted(by_limitations.items())
        ],
        "rows": rows,
    }


def _m06_row(asset: VerifiedSlotAsset, payload: Any) -> dict[str, Any]:
    scope = payload.scope_ref
    _require(scope.representative_root_id == asset.target_scope_key,
             "M06 representative_root_id does not match target_scope_key")
    audit = payload.evidence_coverage_audit
    return {
        **_public_face(asset),
        "representative_root_id": scope.representative_root_id,
        "member_root_ids": _plain(scope.member_root_ids),
        "identity_classification": _plain(scope.m05_identity_classification),
        "mainline_id": scope.mainline_id,
        **_pick(payload, "logic_state", "logic_level", "line_classification",
                "logic_type", "counter_evidence_sufficiency"),
        "supporting_evidence_ref_count": len(payload.supporting_evidence_refs),
        "counter_evidence_ref_count": len(payload.counter_evidence_refs),
        "s_leg_authority_kind": payload.s_leg_producer_authority.authority_kind.value,
        "rejection_info": _pick(payload.rejection_info, "is_rejected", "stage",
                                "reason_codes", "detail"),
        "stage_statuses": _pick(payload.stage_statuses, "admission_status",
                                "evidence_timeline_status", "s_leg_status",
                                "validation_gate_status"),
        "evidence_coverage": None if audit is None else _pick(
            audit, "usable_track_count", "representative_root_hit_count",
            "member_root_hit_count", "window_gap_dates",
            "has_source_visible_time_unknown", "has_captured_time_unknown",
            "has_non_blocking_gap"),
        "diagnostic_codes": _diagnostic_codes(payload.diagnostics),
    }


def extract_m06_rows(assets: tuple[VerifiedSlotAsset, ...]) -> dict[str, Any]:
    """M06 聚合区块：正式 S 腿未启用原样，catalog/timeline/信念正文不入。"""
    return _aggregate(assets, IndustryLogicEvaluationResult, _m06_row)


def _m07_evidence(bundle: Any) -> dict[str, Any] | None:
    if bundle is None:
        return None
    k2 = bundle.k2_sector_effect
    return {
        "k1_limit_up_echelon": _pick(
            bundle.k1_limit_up_echelon, "status", "limit_up_count",
            "streak_count", "max_streak", "echelon_distribution",
            "limit_up_ratio", "known_limit_denom", "reason_codes"),
        "k2_sector_effect": {
            **_pick(k2, "status", "co_movement_strong_count",
                    "co_movement_strong_ratio", "pct_chg_min", "pct_chg_median",
                    "pct_chg_mean", "pct_chg_max", "big_loss_count",
                    "big_loss_ratio", "reason_codes"),
            "top_performers_evidence_count": len(k2.top_performers_evidence),
        },
        "k3_breadth": _pick(
            bundle.k3_breadth, "status", "adv_count", "dec_count",
            "flat_count", "known_denom", "unknown_count", "total_count",
            "adv_ratio", "big_loss_count", "breadth_coverage", "reason_codes"),
        "k4_capital_participation": _pick(
            bundle.k4_capital_participation, "status",
            "tushare_large_net_sum_yuan", "tushare_inflow_stock_ratio",
            "tushare_net_to_amount_ratio", "known_capital_count",
            "capital_missing_count", "capital_coverage_ratio", "f10_status",
            "f10_net_yuan", "reason_codes"),
        "k5_trading_activity": _pick(
            bundle.k5_trading_activity, "status", "flow_traded_amount_status",
            "flow_traded_amount_yuan", "cross_section_rank_status",
            "cross_section_rank_value", "member_amount_min_yuan",
            "member_amount_median_yuan", "member_amount_max_yuan",
            "turnover_rate_pct_median", "turnover_rate_pct_mean",
            "turnover_rate_f_pct_median", "turnover_rate_f_pct_mean",
            "volume_ratio_valid_count", "volume_ratio_missing_count",
            "volume_ratio_mean", "m03_volume_relative_ma_status",
            "reason_codes"),
        "k6_relative_performance": _pick(
            bundle.k6_relative_performance, "status", "return_unit",
            "return_interval", "scope_return_mean", "scope_return_median",
            "benchmark_id", "benchmark_return_m03_ref", "benchmark_return",
            "excess_return_mean", "excess_return_median",
            "multi_day_excess_status", "multi_day_excess_return",
            "core_stocks_m03_status", "reason_codes"),
        "k7_recognition_persistence": _pick(
            bundle.k7_recognition_persistence, "status",
            "persistence_window_days", "observed_trading_days",
            "breadth_persist_days", "capital_persist_days",
            "activity_persist_days", "echelon_persist_days",
            "historical_slice_refs", "reason_codes"),
        # 信念只作参考、无正式数值度量；此键下只有 str 与 exact bool，
        # 不踩渲染 H3 信念数值门。
        "belief_proxy": _pick(bundle.belief_proxy_reference_view, "usage_mode",
                              "formal_belief_metric_frozen"),
    }


def _b2_basis(basis: Any) -> dict[str, Any]:
    return _pick(basis, "n_lo", "unknown", "N_lo", "N_hi", "rank_lo",
                 "rank_hi", "rank", "grade_lo", "grade_hi", "grade")


def _m07_row(asset: VerifiedSlotAsset, payload: Any) -> dict[str, Any]:
    _require(payload.representative_root_id == asset.target_scope_key,
             "M07 representative_root_id does not match target_scope_key")
    conflict = payload.has_internal_scope_conflict
    _require(conflict is None or type(conflict) is bool,
             "has_internal_scope_conflict must be exact bool or None")
    b2 = payload.b2_market_grade
    credibility = payload.credibility_diagnostics
    return {
        **_public_face(asset),
        **_pick(payload, "representative_root_id", "member_root_ids",
                "scope_id", "effective_market_state", "scope_coverage_state",
                "has_internal_scope_conflict"),
        "semantic_status": payload.semantic_evaluation_slot.semantic_status.value,
        "upstream_pinned_ref_count": len(payload.upstream_pinned_refs),
        "diagnostic_codes": _diagnostic_codes(payload.diagnostics),
        "evidence": _m07_evidence(payload.evidence_bundle),
        "b2": None if b2 is None else {
            **_pick(b2, "root_id", "root_name", "rank_universe_ref",
                    "rank_universe_root_count",
                    "member_count_after_st_exclusion", "st_excluded_count",
                    "has_market_evidence", "market_state_raw", "q09_pending",
                    "local_only", "isolation_label", "df07_content_hash",
                    "ths_content_hash", "jiuyan_batch_id", "jiuyan_source_sha256"),
            "raw": _b2_basis(b2.raw),
            "dedup": _b2_basis(b2.dedup),
            "diagnostic_codes": _diagnostic_codes(b2.diagnostics),
        },
        "credibility": {
            **_pick(credibility, "calendar_exchange", "calendar_status",
                    "conflict_evidence_codes", "m01_bc_blocked_indicators",
                    "f10_source_status", "thresholds_frozen"),
            "missing_or_conflict_key_count": len(
                credibility.missing_or_conflict_keys),
        },
    }


def extract_m07_rows(assets: tuple[VerifiedSlotAsset, ...]) -> dict[str, Any]:
    """M07 聚合区块：字符串比率原样，top performers 与冲突键只出计数。"""
    return _aggregate(assets, MarketRecognitionResult, _m07_row)


def extract_m08(asset: VerifiedSlotAsset) -> dict[str, Any]:
    """M08 矩阵一区块：decisions 为真源，projections 只作一致性核。

    无矩阵行在 DTO 里是 ``None``，计数键用 ``"null"`` 明示，不用字面
    ``NONE`` 作判据（B4-17）。
    """
    payload = _validate_asset(asset, MainlineAdjudicationBatchResult)
    projections = {p.decision_id: p for p in payload.daily_row_projections}
    _require(len(projections) == len(payload.daily_row_projections),
             "M08 projection decision_id values must be unique")
    _require(set(projections) == {d.decision_id for d in payload.decisions}
             and len(payload.decisions) == len(projections),
             "M08 decisions and daily_row_projections do not close")
    for decision in payload.decisions:
        projection = projections[decision.decision_id]
        scope = decision.scope_snapshot
        expected = (
            payload.trade_date, payload.adjudication_version,
            None if scope is None else scope.representative_root_id,
            None if scope is None else scope.member_root_ids,
            None if scope is None else scope.identity_classification,
            None if scope is None else scope.resolved_mainline_id,
            decision.matched_matrix_row, decision.mainline_decision,
            decision.one_day_tour_decision, decision.recommendation_action,
            decision.candidate_status, payload.m05_pinned_version_ref,
            decision.m06_pinned_version_ref, decision.m07_pinned_version_ref)
        actual = (
            projection.trade_date, projection.adjudication_version,
            projection.representative_root_id, projection.member_root_ids,
            projection.identity_classification, projection.resolved_mainline_id,
            projection.matched_matrix_row, projection.mainline_decision,
            projection.one_day_tour_decision, projection.recommendation_action,
            projection.candidate_status, projection.m05_pinned_version_ref,
            projection.m06_pinned_version_ref, projection.m07_pinned_version_ref)
        _require(actual == expected,
                 f"M08 projection does not match decision {decision.decision_id!r}")

    def sort_key(decision: Any) -> tuple[bool, str, str]:
        root = (None if decision.scope_snapshot is None
                else decision.scope_snapshot.representative_root_id)
        return (root is None, root or "", decision.decision_id)

    rows = []
    for decision in sorted(payload.decisions, key=sort_key):
        scope = decision.scope_snapshot
        rows.append({
            "decision_id": decision.decision_id,
            "representative_root_id":
                None if scope is None else scope.representative_root_id,
            "member_root_ids":
                None if scope is None else _plain(scope.member_root_ids),
            "identity_classification":
                None if scope is None else scope.identity_classification.value,
            "downstream_dispatch_eligibility":
                None if scope is None
                else scope.downstream_dispatch_eligibility.value,
            "resolved_mainline_id":
                None if scope is None else scope.resolved_mainline_id,
            **_pick(decision, "adjudication_disposition", "matched_matrix_row",
                    "mainline_decision", "one_day_tour_decision",
                    "recommendation_action", "candidate_status",
                    "decision_reason_codes", "summary_rationale",
                    "m06_pinned_version_ref", "m07_pinned_version_ref"),
            "diagnostic_codes": _diagnostic_codes(decision.diagnostics),
        })
    return {
        **_single_face(asset),
        "adjudication_version": payload.adjudication_version,
        "decision_count": len(payload.decisions),
        "review_queue_proposal_count": len(payload.review_queue_proposals),
        "matrix_row_counts": _counts(
            "null" if d.matched_matrix_row is None else d.matched_matrix_row.value
            for d in payload.decisions),
        "diagnostic_code_counts": _diagnostic_code_counts(payload.diagnostics),
        "limitations": _limitations(asset.descriptor),
        "rows": rows,
    }


def extract_rs05(
    *, envelope: FormalHistorySnapshotEnvelope,
    projection: FullMarketLiveAnchorProjection,
) -> dict[str, Any]:
    """RS-05 内部锚面：envelope 直读与 M14 投影双核，只取 exact True。

    ``coverage_status`` / ``content_digest`` 两载体都不暴露，如实出
    ``None`` 并明示缺口（见模块头），不重算、不伪造。非 Live 只计数。
    """
    _require(type(envelope) is FormalHistorySnapshotEnvelope,
             "envelope must be exact FormalHistorySnapshotEnvelope")
    _require(type(projection) is FullMarketLiveAnchorProjection,
             "projection must be exact FullMarketLiveAnchorProjection")
    _require(envelope.read_status is ArtifactStatus.COMPLETE,
             "RS-05 envelope read_status must be COMPLETE to extract")
    _require(type(envelope.is_verified_legal_empty) is bool,
             "RS-05 is_verified_legal_empty must be exact bool")
    _require(projection.snapshot_domain is envelope.snapshot_domain,
             "RS-05 projection domain does not match envelope")
    _require(projection.requested_snapshot_version
             == envelope.echoed_snapshot_version
             == projection.echoed_snapshot_version,
             "RS-05 snapshot version does not close across envelope/projection")
    _require(projection.echoed_as_of_basis == envelope.snapshot_as_of_basis,
             "RS-05 basis does not match projection")
    _require(projection.echoed_trade_date == envelope.trade_date,
             "RS-05 trade_date does not match projection")
    _require(projection.is_verified_legal_empty
             is envelope.is_verified_legal_empty,
             "RS-05 legal-empty does not match projection")
    _require(envelope.is_verified_legal_empty == (len(envelope.records) == 0),
             "RS-05 legal-empty does not match record count")

    records = []
    for record in envelope.records:
        _require(isinstance(record, Mapping),
                 "RS-05 record must be a mapping")
        _require(set(record) == _RS05_RECORD_KEYS,
                 "RS-05 record keys do not equal the closed anchor record set: "
                 f"{sorted(set(record) ^ _RS05_RECORD_KEYS)}")
        _require(type(record["is_live"]) is bool,
                 "RS-05 is_live must be exact bool on every record")
        records.append(record)
    mainline_ids = [r["mainline_id"] for r in records]
    _require(len(set(mainline_ids)) == len(mainline_ids),
             "RS-05 mainline_id values must be unique")
    live = sorted((r for r in records if r["is_live"] is True),
                  key=lambda r: r["root_id"])
    _require(tuple(sorted(r["mainline_id"] for r in live))
             == projection.verified_live_mainline_ids,
             "RS-05 live ids do not equal the M14 projection")
    return {
        "snapshot_version": envelope.echoed_snapshot_version,
        "snapshot_domain": envelope.snapshot_domain.value,
        "snapshot_as_of_basis": envelope.snapshot_as_of_basis,
        "coverage_status": None,
        "content_digest": None,
        "envelope_unavailable_fields": ["content_digest", "coverage_status"],
        "is_verified_legal_empty": envelope.is_verified_legal_empty,
        "record_count": len(records),
        "live_count": len(live),
        "non_live_count": len(records) - len(live),
        "live_records": [_plain(dict(record)) for record in live],
    }


# ---------------------------------------------------------------- 区块/披露

def _group_rows(items, key):
    groups: dict[Any, list[Any]] = {}
    for item in items:
        groups.setdefault(key(item), []).append(item)
    return [groups[k] for k in sorted(groups, key=lambda k: str(k))]


def _verification_groups(verifications):
    """槽位核验同形聚合：全 target 保留，状态/verdict/边码不丢。"""
    out = []
    for group in _group_rows(verifications, lambda r: (
            r.slot_id, r.verification_verdict.value,
            r.upstream_artifact_status.value
            if r.upstream_artifact_status else None,
            r.upstream_publish_eligibility.value
            if r.upstream_publish_eligibility else None,
            r.handover_edge_verdict.value if r.handover_edge_verdict else None,
            tuple(r.handover_reason_codes), r.handover_coexisting_ne_present,
            r.is_not_provided_in_ap_r26)):
        r = group[0]
        out.append({
            "slot_id": r.slot_id,
            "verification_verdict": r.verification_verdict.value,
            "upstream_artifact_status": _plain(r.upstream_artifact_status),
            "upstream_publish_eligibility":
                _plain(r.upstream_publish_eligibility),
            "handover_edge_verdict": _plain(r.handover_edge_verdict),
            "handover_reason_codes": list(r.handover_reason_codes),
            "handover_coexisting_ne_present":
                r.handover_coexisting_ne_present,
            "is_not_provided_in_ap_r26": r.is_not_provided_in_ap_r26,
            "count": len(group),
            "target_scope_keys": sorted(
                x.target_scope_key for x in group
                if x.target_scope_key is not None),
            "diagnostic_code_counts": dict(sorted(Counter(
                d.code for x in group for d in x.diagnostics).items())),
        })
    return out


def _gap_rows(result_set):
    return [{
        "gap_code": g.gap_code.value, "node_id": g.node_id,
        "target_scope_key": g.target_scope_key,
        "reason_text": g.reason_text,
        "affected_downstream_nodes": list(g.affected_downstream_nodes),
    } for g in sorted(result_set.explicit_gaps_and_disclosures,
                      key=lambda g: (g.gap_code.value, g.node_id,
                                     g.target_scope_key))]


def _limitation_groups(descriptors):
    """descriptor limitations 按精确集合聚合（原样文本、原序）。"""
    out = []
    for group in _group_rows(
            descriptors,
            lambda d: (d.producer_module, d.artifact_kind,
                       tuple(d.limitations_and_open_disclosures))):
        d = group[0]
        out.append({
            "producer_module": d.producer_module,
            "artifact_kind": d.artifact_kind,
            "limitations": list(d.limitations_and_open_disclosures),
            "target_scope_keys": sorted(x.target_scope_key for x in group),
        })
    return out


def _statement(verifications, default):
    if any(r.verification_verdict is not SlotVerificationVerdict.VERIFIED_OK
           for r in verifications):
        return StatementCategory.UNKNOWN_MISSING_CONFLICT_OR_LIMIT
    return default


def build_stage4_sections(
    *, result_set: PostMarketReviewResultSet, root_ref: str,
    root_descriptor: AssetDescriptor, m02: VerifiedSlotAsset,
    hard_anchor_descriptor: AssetDescriptor,
    hard_anchor_payload: EquityDailyAnchorSnapshot,
    m05: VerifiedSlotAsset, m06: tuple[VerifiedSlotAsset, ...],
    m07: tuple[VerifiedSlotAsset, ...], m08: VerifiedSlotAsset,
    rs05_envelope: FormalHistorySnapshotEnvelope,
    verifications: tuple[SlotVerificationRecord, ...],
) -> tuple[ReportSectionBlock, ...]:
    """一槽一区块 + 硬锚受限子面 + RS-05 + 质量；不出跨层综合。

    入参须为调用方已完成真实 pinned 读、全绑定、真边与语义比对的资产；
    本函数只确定性抽取/组装，不判定准入、不造数值。质量区块显式带
    template/policy/recipe digest 与 policy_version（WR verifier 可核面）。
    """
    _require(type(result_set) is PostMarketReviewResultSet,
             "result_set must be exact PostMarketReviewResultSet")
    _require(root_descriptor.pinned_version_ref == root_ref,
             "root descriptor ref does not match root_ref")
    by_slot = lambda slot: tuple(r for r in verifications if r.slot_id == slot)
    def block(domain, slot, layer, statement, refs, payload):
        return ReportSectionBlock(
            domain, slot, layer, statement, DisclosureTier.T1_BODY_CRITICAL,
            tuple(refs), None, payload)
    m06_payload, m07_payload = extract_m06_rows(m06), extract_m07_rows(m07)
    projection = result_set.formal_history_anchors.full_market_live_anchor
    rs05_key = (f"rs05:{projection.snapshot_domain.value}:"
                f"{projection.requested_snapshot_version}")
    descriptors = (root_descriptor, m02.descriptor, hard_anchor_descriptor,
                   m05.descriptor, *(a.descriptor for a in m06),
                   *(a.descriptor for a in m07), m08.descriptor)
    gaps = _gap_rows(result_set)
    quality = {
        "restricted_internal_preview": True,
        "report_publish_eligibility": "WITHHELD",
        "approval_state": "NOT_APPROVED",
        "publish_state": "NOT_PUBLISHED",
        "read_semantics": result_set.read_semantics,
        "current_read_not_pit": True,
        "rs05_internal_anchor_not_formal_history": True,
        "dragon_tiger_no_supply_port": True,
        "stale_status": "STALE_CHECK_UNKNOWN",
        "formal_s_leg_enabled": False,
        "cross_layer_synthesis_produced": False,
        "template_id": registry.TEMPLATE_ID,
        "template_version": registry.TEMPLATE_VERSION,
        "template_schema_version": registry.TEMPLATE_SCHEMA_VERSION,
        "template_digest": registry.TEMPLATE_DIGEST,
        "policy_version": registry.POLICY_VERSION,
        "policy_digest": registry.POLICY_DIGEST,
        "recipe_digest": registry.RECIPE_DIGEST,
        "redaction_policy_version": registry.REDACTION_POLICY_VERSION,
        "redaction_probes_explicitly_empty": True,
        "root": {
            "pinned_version_ref": root_ref,
            "content_digest": root_descriptor.content_digest,
            "result_set_version": result_set.result_set_version,
            "assembly_status": result_set.assembly_status.value,
            "digest_publish_eligibility":
                result_set.digest_publish_eligibility.value,
            "has_coexisting_not_evaluable":
                result_set.has_coexisting_not_evaluable,
            "plan_id": result_set.plan_id,
            "plan_version": result_set.plan_version,
            "recipe_kind": result_set.recipe_kind.value,
            "scope_tag": result_set.scope_tag.value,
            "manifest_count": len(result_set.result_set_manifest),
            "pinned_module_ref_count": len(result_set.pinned_module_refs),
            "audit_only_pinned_ref_count":
                len(result_set.audit_only_pinned_refs),
            "explicit_gap_count": len(gaps),
            "semantic_handover_edge_count": len(result_set.handover_edges),
            "limitations": _limitations(root_descriptor),
        },
        "explicit_gaps_and_disclosures": gaps,
        "optional_module_gaps": [g for g in gaps if g["gap_code"] ==
                                 M14DiagnosticCode
                                 .M14_OPTIONAL_MODULE_NOT_SUPPLIED.value],
        "no_supply_port_gaps": [g for g in gaps if g["gap_code"] ==
                                M14DiagnosticCode
                                .M14_NO_SUPPLY_PORT_DISCLOSURE.value],
        "slot_verifications": _verification_groups(verifications),
        "descriptor_limitations_by_exact_set":
            _limitation_groups(descriptors),
        # 阶段2/3 空边/未签边披露只认 descriptor 原文，不追认、不删除。
        "stage2_stage3_handover_edge_disclosures": sorted({
            text for d in descriptors
            for text in d.limitations_and_open_disclosures
            if "HANDOVER_EDGES" in text}),
        "semantic_handover_edge_counts": dict(sorted(Counter(
            f"{e.consumer_node_id}|{e.edge_class.value}|{e.verdict}"
            for e in result_set.handover_edges).items())),
        "belief_reference_only": True,
        "formal_belief_metric_frozen": False,
    }
    fact = StatementCategory.VERIFIED_FACT
    conclusion = StatementCategory.FORMAL_DOMAIN_CONCLUSION
    unknown = StatementCategory.UNKNOWN_MISSING_CONFLICT_OR_LIMIT
    return (
        block(SectionDomain.MARKET_OVERVIEW, m02.slot_id,
              EpistemicLayer.EVIDENCE_LAYER,
              _statement(by_slot(m02.slot_id), fact),
              (m02.descriptor.pinned_version_ref,), extract_m02_composite(m02)),
        block(SectionDomain.MARKET_OVERVIEW, registry.HARD_ANCHOR_SLOT_ID,
              EpistemicLayer.EVIDENCE_LAYER, unknown,
              (hard_anchor_descriptor.pinned_version_ref,),
              extract_hard_anchor(descriptor=hard_anchor_descriptor,
                                  payload=hard_anchor_payload)),
        block(SectionDomain.MAINLINE_REVIEW, m05.slot_id,
              EpistemicLayer.EVIDENCE_LAYER,
              _statement(by_slot(m05.slot_id), fact),
              (m05.descriptor.pinned_version_ref,), extract_m05(m05)),
        block(SectionDomain.MAINLINE_REVIEW, "M06_INDUSTRY_LOGIC",
              EpistemicLayer.EVIDENCE_LAYER,
              _statement(by_slot("M06_INDUSTRY_LOGIC"), conclusion),
              m06_payload["source_pinned_refs"], m06_payload),
        block(SectionDomain.MAINLINE_REVIEW, "M07_MARKET_RECOGNITION",
              EpistemicLayer.EVIDENCE_LAYER,
              _statement(by_slot("M07_MARKET_RECOGNITION"), conclusion),
              m07_payload["source_pinned_refs"], m07_payload),
        block(SectionDomain.MAINLINE_REVIEW, m08.slot_id,
              EpistemicLayer.EVIDENCE_LAYER,
              _statement(by_slot(m08.slot_id), conclusion),
              (m08.descriptor.pinned_version_ref,), extract_m08(m08)),
        block(SectionDomain.MAINLINE_REVIEW, registry.RS05_SLOT_ID,
              EpistemicLayer.EVIDENCE_LAYER, fact, (rs05_key,),
              extract_rs05(envelope=rs05_envelope, projection=projection)),
        block(SectionDomain.DATA_QUALITY_AND_LIMITS, registry.QUALITY_SLOT_ID,
              EpistemicLayer.SYNTHESIS_AND_DISCLOSURE, unknown,
              (root_ref,), quality),
    )


def build_stage4_disclosures(
    *, result_set: PostMarketReviewResultSet, root_ref: str,
    verifications: tuple[SlotVerificationRecord, ...],
    descriptors: tuple[AssetDescriptor, ...] = (),
) -> tuple[DisclosureItem, ...]:
    """固定披露逐条 + gaps/槽位诊断/limitations 同形聚合。

    固定项码/tier/位置/原因逐字取登记表，只附 root ref；gaps 人话以
    CW 原 reason_text 为准并核其等于登记封闭表，未知/篡改人话拒组装。
    """
    _require(type(result_set) is PostMarketReviewResultSet,
             "result_set must be exact PostMarketReviewResultSet")
    items = [replace(item, source_pinned_refs=(root_ref,))
             for item in registry.FIXED_DISCLOSURES]
    refs = {(r.slot_id, r.target_scope_key): r.requested_ref
            for r in verifications if r.requested_ref}
    for group in _group_rows(result_set.explicit_gaps_and_disclosures,
                             lambda g: (g.gap_code.value, g.node_id,
                                        g.reason_text)):
        g = group[0]
        _require(g.reason_text == registry.DIAGNOSTIC_REASON_TEXT[g.gap_code],
                 f"gap reason_text not in closed registry table: {g.gap_code}")
        targets = sorted(x.target_scope_key for x in group)
        location = (f"{g.node_id} {targets[0]}" if len(targets) == 1 else
                    f"{g.node_id} 共{len(targets)}个范围")
        items.append(DisclosureItem(
            g.gap_code.value, registry.DIAGNOSTIC_DISCLOSURE_TIER[g.gap_code],
            g.node_id, location, g.reason_text,
            tuple(sorted({refs[(g.node_id, t)] for t in targets
                          if (g.node_id, t) in refs} or {root_ref}))))
    reason = {
        SlotVerificationVerdict.RESTRICTED_INTERNAL_DISCLOSURE:
            "已保存受限核心槽仅内部预览披露，原状态与诊断原样，不作正向结论。",
        SlotVerificationVerdict.AUTHORITATIVE_SKIPPED_LIVE_EXISTING:
            "已在位，按候选集权威处置跳过本轮判定，无本轮产物引用。",
        SlotVerificationVerdict.RESTRICTED_HARD_ANCHOR_DISCLOSURE:
            "仅 000001.SZ 内部预览受限硬锚，PA4 窄例外，限制原样披露。",
    }
    for group in _group_rows(
            (r for r in verifications
             if r.verification_verdict is not SlotVerificationVerdict.VERIFIED_OK),
            lambda r: (r.slot_id, r.verification_verdict.value,
                       r.upstream_artifact_status.value
                       if r.upstream_artifact_status else None)):
        r = group[0]
        targets = sorted(x.target_scope_key for x in group
                         if x.target_scope_key is not None)
        status = (r.upstream_artifact_status.value
                  if r.upstream_artifact_status else "NO_SAVED_ASSET")
        items.append(DisclosureItem(
            r.verification_verdict.value, DisclosureTier.T1_BODY_CRITICAL,
            r.slot_id,
            f"{r.slot_id} {status} 共{len(group)}个范围",
            reason.get(r.verification_verdict,
                       "槽位核验未通过正向消费，状态与诊断码见质量区块。"),
            tuple(sorted({x.requested_ref for x in group if x.requested_ref}
                         or {root_ref}))))
    for group in _limitation_groups(descriptors):
        if not group["limitations"]:
            continue
        items.append(DisclosureItem(
            "UPSTREAM_LIMITATIONS_AS_RECORDED",
            DisclosureTier.T2_APPENDIX_GENERAL,
            f"{group['producer_module']}_{group['artifact_kind']}",
            (f"{group['producer_module']} {group['artifact_kind']} "
             f"共{len(group['target_scope_keys'])}个范围 "
             f"{group['target_scope_keys'][0]}"),
            "；".join(group["limitations"]), (root_ref,)))
    keys = [(d.tier, d.disclosure_code, d.source_slot_id, d.location_label)
            for d in items]
    _require(len(set(keys)) == len(keys), "disclosure quadruple duplicate")
    return tuple(items)
