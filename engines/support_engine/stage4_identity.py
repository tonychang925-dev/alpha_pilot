"""AlphaPilot 阶段4规范 JSON、登记摘要前镜像与自然键（包 A）。

依据：阶段4接口规格 §3.2（stage4-interface-confirmation-20261214.md）、
Mira 批复 #15 7685895145 B4-13、补批 7686058926、合同形状确认
7686719373 第 6 项（自然键前镜像显式增 restricted_disclosure_refs）。

纯模块：只 import contracts 与 stdlib，不 import runtime、repository 或
任何服务；登记字面（plan、digest 常量等）由调用方传入，本模块不自带
样本计数、不读环境、不含 run_id。无 mock/fallback：非法形状一律
ValueError/TypeError 明示拒绝，绝不降级、绝不占位。

规范法（§3.2 写死）：UTF-8、键排序、无空白 separators、
ensure_ascii=False、allow_nan=False；aware datetime 转 UTC 后固定微秒
``YYYY-MM-DDTHH:MM:SS.ffffffZ``；date 用 isoformat；枚举用 value；
Decimal 对象直接拒（只许调用方已转的原值字符串）；float、bytes、
dataclass、set/frozenset、非 str 键、循环容器、naive datetime 全拒。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import fields, is_dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping

from core.contracts.m12 import SnapshotDomain
from core.contracts.m13 import (
    ApprovedSlotCriticalityPolicy,
    ApprovedTemplateDescriptor,
    AudienceView,
    PinnedRefDigestAnchor,
    ReportDraftSavePayload,
)
from core.contracts.m14 import (
    ApprovedRecipeDescriptor,
    DeclaredNodeRole,
    ExplicitInputBatchBinding,
    M14ScopeTag,
    PostMarketReviewResultSet,
    RecipeKind,
)

_SHA256 = re.compile(r"\A[0-9a-f]{64}\Z")


# ---------------------------------------------------------------- 规范 JSON

def _canonical(value: Any, seen: set[int]) -> Any:
    if value is None or type(value) is bool or type(value) is int:
        return value
    if isinstance(value, Enum):
        # 枚举用 value；value 本身仍须是规范标量（str 封闭枚举为常态）。
        if type(value.value) is not str:
            raise TypeError(f"enum value must be str, got {value!r}")
        return value.value
    if type(value) is str:
        return value
    if type(value) is datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("naive datetime is not canonicalizable")
        utc = value.astimezone(timezone.utc)
        return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond:06d}Z"
    if type(value) is date:
        return value.isoformat()
    if isinstance(value, (list, tuple, Mapping)):
        marker = id(value)
        if marker in seen:
            raise ValueError("cyclic container is not canonicalizable")
        seen.add(marker)
        try:
            if isinstance(value, Mapping):
                out: dict[str, Any] = {}
                for key, item in value.items():
                    if type(key) is not str:
                        raise TypeError(f"mapping key must be str, got {key!r}")
                    out[key] = _canonical(item, seen)
                return out
            return [_canonical(item, seen) for item in value]
        finally:
            seen.discard(marker)
    # Decimal（只许已转原值字符串）、float、bytes、dataclass、set 等全拒。
    raise TypeError(
        f"{type(value).__name__} is not canonicalizable in stage4 identity")


def canonical_stage4_json(value: Any) -> str:
    """§3.2 规范 JSON 文本；非法类型/循环/naive 时间明示拒绝。"""
    return json.dumps(
        _canonical(value, set()), sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False)


def stage4_digest(value: Any) -> str:
    """规范 JSON 的 UTF-8 SHA-256（小写 64 位）。"""
    return hashlib.sha256(
        canonical_stage4_json(value).encode("utf-8")).hexdigest()


def validate_plain_any(value: Any, *, field_name: str) -> tuple[str, ...]:
    """Any 面严核（recipe_parameters / structured_payload）。

    只许 None、exact bool、exact int、exact str、list、tuple、str 键
    Mapping；dataclass、bytes、float、Decimal、枚举、date/datetime、
    set、非 str 键、循环容器逐项登记问题。回问题元组（空 = 通过），
    不抛错、不修正、不丢弃。
    """
    problems: list[str] = []

    def walk(item: Any, path: str, seen: set[int]) -> None:
        if item is None or type(item) in (bool, int, str):
            return
        if isinstance(item, (list, tuple, Mapping)):
            marker = id(item)
            if marker in seen:
                problems.append(f"{path}: cyclic container")
                return
            seen.add(marker)
            try:
                if isinstance(item, Mapping):
                    for key, sub in item.items():
                        if type(key) is not str:
                            problems.append(
                                f"{path}: mapping key must be str, got {key!r}")
                            continue
                        walk(sub, f"{path}.{key}", seen)
                else:
                    for index, sub in enumerate(item):
                        walk(sub, f"{path}[{index}]", seen)
            finally:
                seen.discard(marker)
            return
        problems.append(
            f"{path}: {type(item).__name__} is not allowed in a plain Any field")

    walk(value, field_name, set())
    return tuple(problems)


# ------------------------------------------------------- 登记 DTO 前镜像

def _dto_plain(value: Any) -> Any:
    """冻结登记 DTO 的全字段普通形（字段增删必换摘要，零静默丢字段）。

    枚举取 value；Decimal 以原值字符串加类型标（identity 面不收
    Decimal 对象，DTO 内 Decimal 在此显式转 str，保标度）；frozenset
    排序成列表；其余非法类型交 canonical 面拒绝。
    """
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _dto_plain(getattr(value, f.name))
                for f in fields(value)}
    if isinstance(value, Enum):
        return value.value
    if type(value) is Decimal:
        return {"__decimal__": str(value)}
    if isinstance(value, Mapping):
        return {key: _dto_plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_dto_plain(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_dto_plain(item) for item in value)
    return value


def recipe_preimage(recipe: ApprovedRecipeDescriptor) -> dict[str, Any]:
    if type(recipe) is not ApprovedRecipeDescriptor:
        raise TypeError("recipe must be exact ApprovedRecipeDescriptor")
    return _dto_plain(recipe)


def compute_recipe_digest(recipe: ApprovedRecipeDescriptor) -> str:
    return stage4_digest(recipe_preimage(recipe))


def slot_policy_preimage(
        policy: ApprovedSlotCriticalityPolicy) -> dict[str, Any]:
    if type(policy) is not ApprovedSlotCriticalityPolicy:
        raise TypeError("policy must be exact ApprovedSlotCriticalityPolicy")
    return _dto_plain(policy)


def compute_slot_policy_digest(policy: ApprovedSlotCriticalityPolicy) -> str:
    return stage4_digest(slot_policy_preimage(policy))


def template_preimage(template: ApprovedTemplateDescriptor) -> dict[str, Any]:
    if type(template) is not ApprovedTemplateDescriptor:
        raise TypeError("template must be exact ApprovedTemplateDescriptor")
    return _dto_plain(template)


def compute_template_digest(template: ApprovedTemplateDescriptor) -> str:
    return stage4_digest(template_preimage(template))


# ---------------------------------------------------------------- 自然键

def _require_text(name: str, value: Any) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{name} must be a non-blank str")
    return value


def _require_digest(name: str, value: Any) -> str:
    if type(value) is not str or not _SHA256.match(value):
        raise ValueError(f"{name} must be a lowercase 64-char SHA-256")
    return value


def _require_moment(trade_date: Any, cutoff_at: Any) -> None:
    if type(trade_date) is not date:
        raise TypeError("trade_date must be exact date")
    if type(cutoff_at) is not datetime or cutoff_at.tzinfo is None \
            or cutoff_at.utcoffset() is None:
        raise ValueError("cutoff_at must be an aware datetime")


def _sorted_ref_rows(
        name: str,
        rows: tuple[tuple[str, str, str, str], ...],
) -> list[list[str]]:
    if type(rows) is not tuple:
        raise TypeError(f"{name} must be a tuple")
    seen: set[tuple[str, str]] = set()
    out: list[list[str]] = []
    for row in rows:
        if type(row) is not tuple or len(row) != 4:
            raise ValueError(
                f"{name} rows must be (node_id, target_scope_key, "
                "pinned_version_ref, content_digest)")
        node_id, target, ref, digest = row
        _require_text(f"{name}.node_id", node_id)
        _require_text(f"{name}.target_scope_key", target)
        _require_text(f"{name}.pinned_version_ref", ref)
        _require_digest(f"{name}.content_digest", digest)
        if (node_id, target) in seen:
            raise ValueError(f"{name} has duplicate (node_id, target) {row[:2]}")
        seen.add((node_id, target))
        out.append([node_id, target, ref, digest])
    return sorted(out)


def result_set_version_preimage(
    *, plan_id: str, plan_version: str, recipe_kind: RecipeKind,
    scope_tag: M14ScopeTag, trade_date: date, cutoff_at: datetime,
    read_semantics: str, recipe_digest: str,
    rs05_snapshot_versions: tuple[tuple[SnapshotDomain, str], ...],
    reused_refs: tuple[tuple[str, str, str, str], ...],
    restricted_disclosure_refs: tuple[tuple[str, str, str, str], ...],
    explicit_input_batches: tuple[ExplicitInputBatchBinding, ...],
    filter_rationale_refs: tuple[str, ...],
    parent_result_set_version_ref: str | None,
    requested_return_unit: str | None = None,
) -> dict[str, Any]:
    """CW 自然键前镜像（§3.2 逐字段；空批次写空列表、parent 写 null）。

    A12-REG-02（OPEN-M14-03 冻结 2026-12-28）：recipe_parameters 含
    requested_return_unit 时其枚举值入前镜像，基准（RATIO）与实验
    （PCT）自然键由此机械区分；不含时前镜像与 stage4 原形逐字一致。
    """
    if requested_return_unit is not None \
            and requested_return_unit not in ("RATIO", "PCT"):
        raise ValueError(
            "requested_return_unit must be RATIO or PCT when present")
    _require_moment(trade_date, cutoff_at)
    if type(recipe_kind) is not RecipeKind \
            or type(scope_tag) is not M14ScopeTag:
        raise TypeError("recipe_kind/scope_tag must be exact contract enums")
    if type(rs05_snapshot_versions) is not tuple:
        raise TypeError("rs05_snapshot_versions must be a tuple")
    domains: set[SnapshotDomain] = set()
    rs05: list[list[str]] = []
    for row in rs05_snapshot_versions:
        if type(row) is not tuple or len(row) != 2 \
                or type(row[0]) is not SnapshotDomain:
            raise ValueError(
                "rs05_snapshot_versions rows must be (SnapshotDomain, str)")
        if row[0] in domains:
            raise ValueError(f"duplicate RS-05 domain {row[0].value}")
        domains.add(row[0])
        rs05.append([row[0].value,
                     _require_text("rs05 snapshot version", row[1])])
    if type(explicit_input_batches) is not tuple or any(
            type(b) is not ExplicitInputBatchBinding
            for b in explicit_input_batches):
        raise TypeError(
            "explicit_input_batches must be tuple[ExplicitInputBatchBinding]")
    batches = [[_require_text("batch_key", b.batch_key),
                _require_text("batch_value", b.batch_value)]
               for b in explicit_input_batches]
    if len({b[0] for b in batches}) != len(batches):
        raise ValueError("explicit_input_batches has duplicate batch_key")
    if type(filter_rationale_refs) is not tuple:
        raise TypeError("filter_rationale_refs must be a tuple")
    if parent_result_set_version_ref is not None:
        _require_text("parent_result_set_version_ref",
                      parent_result_set_version_ref)
    reused = _sorted_ref_rows("reused_refs", reused_refs)
    restricted = _sorted_ref_rows(
        "restricted_disclosure_refs", restricted_disclosure_refs)
    overlap = ({(r[0], r[1]) for r in reused}
               & {(r[0], r[1]) for r in restricted})
    if overlap:
        raise ValueError(
            f"reused and restricted refs overlap on {sorted(overlap)}")
    preimage = {
        "plan_id": _require_text("plan_id", plan_id),
        "plan_version": _require_text("plan_version", plan_version),
        "recipe_kind": recipe_kind.value,
        "scope_tag": scope_tag.value,
        "trade_date": trade_date,
        "cutoff_at": cutoff_at,
        "read_semantics": _require_text("read_semantics", read_semantics),
        "recipe_digest": _require_digest("recipe_digest", recipe_digest),
        "rs05_snapshot_versions": sorted(rs05),
        "reused_refs": reused,
        "restricted_disclosure_refs": restricted,
        "explicit_input_batches": sorted(batches),
        # filter 用登记元组原序（§3.2），不排序。
        "filter_rationale_refs": [
            _require_text("filter_rationale_ref", r)
            for r in filter_rationale_refs],
        "parent_result_set_version_ref": parent_result_set_version_ref,
    }
    if requested_return_unit is not None:
        preimage["requested_return_unit"] = requested_return_unit
    return preimage


def derive_result_set_version(
    *, plan_id: str, plan_version: str, recipe_kind: RecipeKind,
    scope_tag: M14ScopeTag, trade_date: date, cutoff_at: datetime,
    read_semantics: str, recipe_digest: str,
    rs05_snapshot_versions: tuple[tuple[SnapshotDomain, str], ...],
    reused_refs: tuple[tuple[str, str, str, str], ...],
    restricted_disclosure_refs: tuple[tuple[str, str, str, str], ...],
    explicit_input_batches: tuple[ExplicitInputBatchBinding, ...],
    filter_rationale_refs: tuple[str, ...],
    parent_result_set_version_ref: str | None,
    requested_return_unit: str | None = None,
) -> str:
    """``r26-{yyyymmdd}-{sha256}`` 全 64 位；run_id 不在签名内、结构性不入键。"""
    preimage = result_set_version_preimage(
        plan_id=plan_id, plan_version=plan_version, recipe_kind=recipe_kind, scope_tag=scope_tag, trade_date=trade_date, cutoff_at=cutoff_at, read_semantics=read_semantics, recipe_digest=recipe_digest, rs05_snapshot_versions=rs05_snapshot_versions, reused_refs=reused_refs, restricted_disclosure_refs=restricted_disclosure_refs, explicit_input_batches=explicit_input_batches, filter_rationale_refs=filter_rationale_refs, parent_result_set_version_ref=parent_result_set_version_ref, requested_return_unit=requested_return_unit)
    return (f"r26-{trade_date:%Y%m%d}-"
            f"{stage4_digest(preimage)}")


def result_set_version_from_payload(payload: PostMarketReviewResultSet) -> str:
    """由 payload 本身重算 CW 自然键（verifier 面，7686719373 第 6 项）。

    reused 取 manifest 内有 pinned ref 的记录（forward 与核心 audit
    同源，skipped 无 ref 不另列——由 M05 ref/digest、recipe 谓词三元组
    与 path 唯一派生）；restricted 取 audit_only 内
    RESTRICTED_DISCLOSURE_ONLY 条目。explicit_input_batches 本阶段恒空
    （payload 无此字段，§3.2 明文仍写空列表）。recipe_parameters 只许
    recipe_digest 一键。任一形状不符明示拒绝，不占位、不降级。
    """
    if type(payload) is not PostMarketReviewResultSet:
        raise TypeError("payload must be exact PostMarketReviewResultSet")
    problems = validate_plain_any(
        payload.recipe_parameters, field_name="recipe_parameters")
    if problems:
        raise ValueError("; ".join(problems))
    if not isinstance(payload.recipe_parameters, Mapping) \
            or set(payload.recipe_parameters) not in (
                {"recipe_digest"},
                {"recipe_digest", "requested_return_unit"}):
        raise ValueError(
            "recipe_parameters must contain exactly the recipe_digest key "
            "plus optional OPEN-M14-03 requested_return_unit")
    anchors = payload.formal_history_anchors
    rs05 = [(anchors.full_market_live_anchor.snapshot_domain,
             anchors.full_market_live_anchor.requested_snapshot_version)]
    rs05 += [(a.snapshot_domain, a.requested_snapshot_version)
             for a in anchors.implicated_rs05_anchors]
    reused: list[tuple[str, str, str, str]] = []
    for record in payload.result_set_manifest:
        if record.pinned_version_ref is None:
            continue
        if record.upstream_content_digest is None:
            raise ValueError(
                f"manifest {record.node_id}/{record.target_scope_key} has "
                "a pinned ref without a content digest")
        reused.append((record.node_id, record.target_scope_key,
                       record.pinned_version_ref,
                       record.upstream_content_digest))
    restricted = tuple(
        (entry.node_id, entry.target_scope_key, entry.pinned_version_ref,
         entry.content_digest)
        for entry in payload.audit_only_pinned_refs
        if entry.declared_role is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY)
    return derive_result_set_version(
        plan_id=payload.plan_id, plan_version=payload.plan_version,
        recipe_kind=payload.recipe_kind, scope_tag=payload.scope_tag,
        trade_date=payload.trade_date, cutoff_at=payload.cutoff_at,
        read_semantics=payload.read_semantics,
        recipe_digest=payload.recipe_parameters["recipe_digest"],
        rs05_snapshot_versions=tuple(rs05), reused_refs=tuple(reused),
        restricted_disclosure_refs=restricted, explicit_input_batches=(),
        filter_rationale_refs=payload.filter_rationale_refs,
        parent_result_set_version_ref=payload.parent_result_set_version_ref,
        requested_return_unit=payload.recipe_parameters.get(
            "requested_return_unit"))


def report_version_preimage(
    *, ap_r26_ref: str, ap_r26_digest: str, template_id: str,
    template_version: str, schema_version: str, template_digest: str,
    policy_version: str, audience_view: AudienceView,
    trade_date: date, cutoff_at: datetime,
    anchors: tuple[PinnedRefDigestAnchor, ...],
) -> dict[str, Any]:
    """WR 自然键前镜像（§3.2：根、核心、audit 核心与硬锚 anchors 全入）。"""
    _require_moment(trade_date, cutoff_at)
    if type(audience_view) is not AudienceView:
        raise TypeError("audience_view must be exact AudienceView")
    if type(anchors) is not tuple or any(
            type(a) is not PinnedRefDigestAnchor for a in anchors):
        raise TypeError("anchors must be tuple[PinnedRefDigestAnchor]")
    rows = _sorted_ref_rows("anchors", tuple(
        (a.slot_id, a.target_scope_key, a.pinned_version_ref,
         a.content_digest) for a in anchors))
    return {
        "ap_r26_ref": _require_text("ap_r26_ref", ap_r26_ref),
        "ap_r26_digest": _require_digest("ap_r26_digest", ap_r26_digest),
        "template_id": _require_text("template_id", template_id),
        "template_version": _require_text("template_version", template_version),
        "schema_version": _require_text("schema_version", schema_version),
        "template_digest": _require_digest("template_digest", template_digest),
        "policy_version": _require_text("policy_version", policy_version),
        "audience_view": audience_view.value,
        "trade_date": trade_date,
        "cutoff_at": cutoff_at,
        "anchors": rows,
    }


def derive_report_version(
    *, ap_r26_ref: str, ap_r26_digest: str, template_id: str,
    template_version: str, schema_version: str, template_digest: str,
    policy_version: str, audience_view: AudienceView,
    trade_date: date, cutoff_at: datetime,
    anchors: tuple[PinnedRefDigestAnchor, ...],
) -> str:
    """``pmr-{yyyymmdd}-internal-{sha256}`` 全 64 位（§3.2）。"""
    preimage = report_version_preimage(
        ap_r26_ref=ap_r26_ref, ap_r26_digest=ap_r26_digest, template_id=template_id, template_version=template_version, schema_version=schema_version, template_digest=template_digest, policy_version=policy_version, audience_view=audience_view, trade_date=trade_date, cutoff_at=cutoff_at, anchors=anchors)
    return (f"pmr-{trade_date:%Y%m%d}-internal-"
            f"{stage4_digest(preimage)}")


def report_version_from_payload(
    payload: ReportDraftSavePayload, *, template_digest: str,
    policy_version: str, ap_r26_digest: str,
) -> str:
    """由 WR payload + 登记可查三值重算 report_version（verifier 面）。"""
    if type(payload) is not ReportDraftSavePayload:
        raise TypeError("payload must be exact ReportDraftSavePayload")
    return derive_report_version(
        ap_r26_ref=payload.ap_r26_execution_ref,
        ap_r26_digest=ap_r26_digest, template_id=payload.template_id,
        template_version=payload.template_version,
        schema_version=payload.schema_version,
        template_digest=template_digest, policy_version=policy_version,
        audience_view=payload.audience_view, trade_date=payload.trade_date,
        cutoff_at=payload.cutoff_at,
        anchors=payload.referenced_pinned_version_digests)


# ---------------------------------------------- 按交易日钉定的 RS-05 版本名

LEGACY_RS05_TRADE_DATE = date(2026, 12, 3)
LEGACY_RS05_SNAPSHOT_VERSION = "rs05-registry-live-20261203-dblive001-internal-v1"


def rs05_snapshot_version_for_date(trade_date: date) -> str:
    """返回指定交易日唯一登记的 RS-05 REGISTRY_LIVE_IDENTITY 快照版本名。

    2026-12-03 严格保留旧验收钉死字面 ``rs05-registry-live-20261203-dblive001-internal-v1``，
    绝不静默改动；其余交易日确定性绑定 ``rs05-registry-live-{YYYYMMDD}-internal-v1``。
    """
    if type(trade_date) is not date:
        raise TypeError("trade_date must be exact date")
    if trade_date == LEGACY_RS05_TRADE_DATE:
        return LEGACY_RS05_SNAPSHOT_VERSION
    return f"rs05-registry-live-{trade_date:%Y%m%d}-internal-v1"


def is_registered_rs05_snapshot_version(version: Any, trade_date: date) -> bool:
    """严格判定快照版本是否等于该交易日唯一登记的 RS-05 版本名。"""
    if type(version) is not str or type(trade_date) is not date:
        return False
    return version == rs05_snapshot_version_for_date(trade_date)
