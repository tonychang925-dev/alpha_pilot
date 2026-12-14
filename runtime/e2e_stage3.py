"""AlphaPilot 阶段3装配根：M08 主线判定接真 M12 的内部验收入口。

正式路径只从阶段2最终对账原件取固定 pinned refs（先核字节+SHA-256，
不符即停；M05 走独立字段，M06 正式/M07 最终按代表根 1-1 严格组装，
研究 kind 明文排除，缺失/重复/多余在装配前置 fail-closed）。显式子集
与新 refs 重评走同一真适配：子集只带子集 bindings，新 refs 必须是一份
不可变绑定 JSON；正式装配不提供手填 ``adjudication_version`` 的入口，
``parent_version_ref`` 首轮恒 None，stale/生效选择/分析师合并后置。

M08 只经 M12 pinned 读口消费，不直连 5432/原始表；写入只进调用方
给定的 5434 隔离 schema（默认 ``e2e_20261203_internal``，拒绝 public），
凭证只经 PGPASSFILE 引用、不读值不打印。CURRENT_READ，不宣称 PIT；
正式 S 腿不启用，12-03 没出现的矩阵行如实记未覆盖，空队列如实报告。
本文件本身不决定何时真跑。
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

from core.contracts.m05 import (
    ArtifactStatus,
    FixedCandidateSet,
    IdentityClassification,
    SaveStatus,
)
from core.contracts.m08 import (
    READ_SEMANTICS_PHASE1A,
    MainlineAdjudicationRequest,
    MatrixRowId,
)
from engines.decision_engine.m08_mainline_adjudication import (
    run_m08_mainline_adjudication,
)
from engines.support_engine.m12_collaboration import M12Service
from runtime.e2e_stage1 import M12_CONNECT_PARAMS
from runtime.e2e_stage3_m08 import (
    CUTOFF_AT,
    PURPOSE,
    SCHEMA,
    TRADE_DATE,
    BoundPinnedAsset,
    CandidateInputBinding,
    M12M08ReadAdapter,
    M12M08SaveAdapter,
    Stage3InputBindings,
    make_m08_context,
)
from source_adapters.market.m12_postgres import (
    DEFAULT_PGPASSFILE,
    STAGE1_SHAPE,
    bootstrap_m12,
)

KB_STAGE2_FIX = Path(
    "/Users/admin/Documents/ai-theme-knowledge/project-control/"
    "alphapilot-stage2-fix")
RECONCILIATION_PATH = KB_STAGE2_FIX / "reconciliation-m01-b.json"
RECONCILIATION_BYTES = 108210184
RECONCILIATION_SHA256 = (
    "0f4b09108a34013060c12f8b47fe2e0c5c07627de27ebdb45eb43812e32d2908")
MANIFEST_PATH = KB_STAGE2_FIX / "m01-manifest-20261213.json"
MANIFEST_BYTES = 1896
MANIFEST_SHA256 = (
    "72b94a24e28bb2fee7d6a02090031e9041e8ce3ba1fc302ac91ea579955a615e")
M05_PINNED_REF = (
    "m12:CORE_AUTHORITATIVE:M05:FIXED_CANDIDATE_SET:"
    "m05-20261203-v1-9946ab9c0fffca16")
BINDINGS_SCHEMA = "AP-E2E-STAGE3-M08-BINDINGS-v1"

_ELIGIBLE = (IdentityClassification.FIRST_TIME,
             IdentityClassification.HISTORICAL_RESTART)
_DIGEST_RE = re.compile(r"[0-9a-f]{64}\Z")


class Stage3Blocked(RuntimeError):
    """装配前置 fail-closed：原件/绑定/集合不符，不连库猜版、不缩集。"""


@dataclass(frozen=True)
class Stage3RunResult:
    run_id: str
    output_path: Path
    failures: tuple[str, ...]
    batch_status: str | None
    save_status: str
    pinned_version_ref: str | None
    adjudication_version: str | None
    content_digest: str | None


@dataclass(frozen=True)
class _InputSource:
    kind: str  # stage2_reconciliation / explicit_bindings
    m05: BoundPinnedAsset
    candidates: tuple[CandidateInputBinding, ...]
    targets: tuple[str, ...] | None
    has_targets: bool
    state: Mapping[str, Any]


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


def _sha256_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise Stage3Blocked(message)


def _bound(ref: Any, digest: Any, what: str) -> BoundPinnedAsset:
    _require(isinstance(ref, str) and bool(ref.strip()),
             f"{what} pinned_version_ref 缺失/空白")
    _require(isinstance(digest, str) and _DIGEST_RE.fullmatch(digest) is not None,
             f"{what} content_digest 非 64 位小写十六进制")
    try:
        return BoundPinnedAsset(ref, digest)
    except ValueError as exc:
        raise Stage3Blocked(f"{what} 绑定无效: {exc}") from exc


# ---------------------------------------------------------------------------
# 阶段2最终原件载入
# ---------------------------------------------------------------------------

def _check_asset_row(row: Any, *, module: str, kind: str, rep: str,
                     trade_date: date) -> BoundPinnedAsset:
    what = f"{module} root={rep}"
    _require(isinstance(row, dict), f"{what} 资产行非 dict")
    for name, expected in (("producer_module", module),
                           ("artifact_kind", kind),
                           ("trade_date", trade_date.isoformat()),
                           ("save_status", "SAVED"),
                           ("representative_root_id", rep)):
        _require(row.get(name) == expected,
                 f"{what} {name}={row.get(name)!r} != {expected!r}")
    bound = _bound(row.get("pinned_version_ref"), row.get("content_digest"), what)
    receipt, readback = row.get("receipt"), row.get("readback")
    _require(isinstance(receipt, dict) and isinstance(readback, dict),
             f"{what} receipt/readback 缺失")
    _require(receipt.get("save_status") == "SAVED"
             and receipt.get("pinned_version_ref") == bound.pinned_version_ref
             and receipt.get("echoed_content_digest") == bound.expected_content_digest,
             f"{what} receipt 与行 ref/digest 不符")
    _require(readback.get("read_status") == "COMPLETE"
             and readback.get("save_status") == "SAVED"
             and readback.get("pinned_version_ref") == bound.pinned_version_ref
             and readback.get("payload_content_digest")
             == bound.expected_content_digest,
             f"{what} readback 与行 ref/digest 不符")
    descriptor = readback.get("descriptor")
    _require(isinstance(descriptor, dict), f"{what} descriptor 缺失")
    for name, expected in (
            ("producer_module", module), ("artifact_kind", kind),
            ("pinned_version_ref", bound.pinned_version_ref),
            ("content_digest", bound.expected_content_digest),
            ("target_scope_key", rep),
            ("trade_date", trade_date.isoformat()),
            ("read_semantics", READ_SEMANTICS_PHASE1A)):
        _require(descriptor.get(name) == expected,
                 f"{what} descriptor.{name}={descriptor.get(name)!r} != {expected!r}")
    return bound


def _assets_by_rep(assets: Any, *, module: str, kind: str,
                   trade_date: date) -> dict[str, BoundPinnedAsset]:
    out: dict[str, BoundPinnedAsset] = {}
    for row in assets:
        if not isinstance(row, dict) or row.get("producer_module") != module \
                or row.get("artifact_kind") != kind:
            continue
        rep = row.get("representative_root_id")
        _require(isinstance(rep, str) and bool(rep.strip()),
                 f"assets {module}:{kind} 代表根缺失")
        _require(rep not in out, f"assets {module}:{kind} 代表根重复/多版: {rep}")
        out[rep] = _check_asset_row(row, module=module, kind=kind, rep=rep,
                                    trade_date=trade_date)
    return out


def load_reconciliation_bindings(
        path: Path = RECONCILIATION_PATH, *,
        manifest_path: Path | None = MANIFEST_PATH,
        trade_date: date = TRADE_DATE,
        cutoff_at: datetime = CUTOFF_AT) -> _InputSource:
    """先核原件（及清单）字节+SHA，不符即停；再只解析一次并严格组装。"""
    if not path.is_file():
        raise Stage3Blocked(f"阶段2对账原件不存在: {path}")
    size, sha = _sha256_file(path)
    _require((size, sha) == (RECONCILIATION_BYTES, RECONCILIATION_SHA256),
             f"reconciliation 字节/SHA-256 不符，停: {size} {sha}")
    manifest_state = None
    if manifest_path is not None:
        _require(manifest_path.is_file(), f"阶段2清单不存在: {manifest_path}")
        m_size, m_sha = _sha256_file(manifest_path)
        _require((m_size, m_sha) == (MANIFEST_BYTES, MANIFEST_SHA256),
                 f"manifest 字节/SHA-256 不符，停: {m_size} {m_sha}")
        manifest_state = {"path": str(manifest_path), "bytes": m_size,
                          "sha256": m_sha}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Stage3Blocked(f"reconciliation 不可解析: {exc}") from exc
    _require(isinstance(doc, dict), "reconciliation 顶层非 dict")
    for name, expected in (
            ("stage", "e2e-stage2"), ("trade_date", trade_date.isoformat()),
            ("cutoff_at", cutoff_at.isoformat()), ("schema", SCHEMA),
            ("read_semantics", READ_SEMANTICS_PHASE1A),
            ("purpose", "E2E_STAGE2_20261203_INTERNAL")):
        _require(doc.get(name) == expected,
                 f"reconciliation {name}={doc.get(name)!r} != {expected!r}")
    _require(doc.get("failures") == [], "reconciliation failures 非空，停")

    # M05 独立字段（不在 assets 内）；固定 ref + descriptor 全交叉。
    m05_doc = doc.get("m05")
    _require(isinstance(m05_doc, dict), "reconciliation m05 独立字段缺失")
    _require(m05_doc.get("pinned_version_ref") == M05_PINNED_REF,
             "M05 pinned ref 与派单固定 ref 不符")
    m05 = _bound(m05_doc.get("pinned_version_ref"),
                 m05_doc.get("content_digest"), "M05")
    version = m05_doc.get("candidate_set_version")
    descriptor = m05_doc.get("descriptor")
    _require(isinstance(version, str) and bool(version.strip())
             and isinstance(descriptor, dict), "M05 version/descriptor 缺失")
    for name, expected in (
            ("producer_module", "M05"), ("artifact_kind", "FIXED_CANDIDATE_SET"),
            ("pinned_version_ref", m05.pinned_version_ref),
            ("content_digest", m05.expected_content_digest),
            ("natural_version_key", version), ("target_scope_key", "MARKET_WIDE"),
            ("trade_date", trade_date.isoformat()),
            ("read_semantics", READ_SEMANTICS_PHASE1A)):
        _require(descriptor.get(name) == expected,
                 f"M05 descriptor.{name}={descriptor.get(name)!r} != {expected!r}")

    assets = doc.get("assets")
    _require(isinstance(assets, list), "reconciliation assets 非 list")
    asset_m06 = _assets_by_rep(assets, module="M06",
                               kind="INDUSTRY_LOGIC_EVALUATION",
                               trade_date=trade_date)
    asset_m07 = _assets_by_rep(assets, module="M07",
                               kind="MARKET_RECOGNITION_RESULT",
                               trade_date=trade_date)
    research = [a for a in assets if isinstance(a, dict)
                and a.get("artifact_kind") == "INDUSTRY_LOGIC_RESEARCH_EVALUATION"]
    research_refs = {a.get("pinned_version_ref") for a in research}

    m06_rows = (doc.get("m06") or {}).get("rows")
    m07_rows = (doc.get("m07") or {}).get("rows")
    _require(isinstance(m06_rows, list) and isinstance(m07_rows, list),
             "reconciliation m06.rows/m07.rows 缺失")
    row_m06: dict[str, BoundPinnedAsset] = {}
    for row in m06_rows:
        _require(isinstance(row, dict), "m06 row 非 dict")
        rep = row.get("representative_root_id")
        _require(isinstance(rep, str) and bool(rep.strip()) and rep not in row_m06,
                 f"m06 rows 代表根缺失/重复: {rep!r}")
        row_m06[rep] = _check_asset_row(
            row.get("formal"), module="M06", kind="INDUSTRY_LOGIC_EVALUATION",
            rep=rep, trade_date=trade_date)
    row_m07: dict[str, BoundPinnedAsset] = {}
    for row in m07_rows:
        _require(isinstance(row, dict), "m07 row 非 dict")
        rep = row.get("representative_root_id")
        _require(isinstance(rep, str) and bool(rep.strip()) and rep not in row_m07,
                 f"m07 rows 代表根缺失/重复: {rep!r}")
        row_m07[rep] = _check_asset_row(
            row, module="M07", kind="MARKET_RECOGNITION_RESULT", rep=rep,
            trade_date=trade_date)
    _require(row_m06 == asset_m06, "m06.rows[].formal 与 assets 正式集不 1-1")
    _require(row_m07 == asset_m07, "m07.rows 与 assets 最终集不 1-1")
    _require(set(row_m06) == set(row_m07),
             "M06 正式与 M07 最终代表根集不相等: "
             f"only_m06={sorted(set(row_m06) - set(row_m07))} "
             f"only_m07={sorted(set(row_m07) - set(row_m06))}")
    formal_refs = {b.pinned_version_ref for b in (*row_m06.values(),
                                                  *row_m07.values())}
    _require(not (formal_refs & research_refs), "研究 kind ref 混入正式集")
    candidates = tuple(CandidateInputBinding(rep, row_m06[rep], row_m07[rep])
                       for rep in row_m06)
    state = {
        "kind": "stage2_reconciliation", "path": str(path), "bytes": size,
        "sha256": sha, "manifest": manifest_state,
        "m05_candidate_set_version": version,
        "m06_formal_count": len(row_m06), "m07_final_count": len(row_m07),
        "m06_research_excluded_count": len(research),
        "m06_research_excluded_refs": sorted(r for r in research_refs if r),
        "stage2_run_id": doc.get("run_id"),
    }
    del doc  # 原件约 108MB；提取绑定后释放全量结构
    return _InputSource("stage2_reconciliation", m05, candidates, None, False,
                        state)


# ---------------------------------------------------------------------------
# 显式新 refs 绑定 JSON（重评最小版）
# ---------------------------------------------------------------------------

def load_explicit_bindings(path: Path, *, trade_date: date = TRADE_DATE,
                           cutoff_at: datetime = CUTOFF_AT) -> _InputSource:
    """一份新的不可变绑定清单；形状封闭，不扫库、不猜父版、不手填版本。

    ``{"schema": BINDINGS_SCHEMA, "trade_date": ..., "cutoff_at": ...,
    "read_semantics": "CURRENT_READ", "targets": null | [rep, ...],
    "m05": {"pinned_version_ref": ..., "expected_content_digest": ...},
    "candidates": [{"representative_root_id": ..., "m06": {...} | null,
    "m07": {...} | null}]}``
    """
    _require(path.is_file(), f"绑定 JSON 不存在: {path}")
    size, sha = _sha256_file(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Stage3Blocked(f"绑定 JSON 不可解析: {exc}") from exc
    _require(isinstance(doc, dict) and set(doc) == {
        "schema", "trade_date", "cutoff_at", "read_semantics", "targets",
        "m05", "candidates"}, "绑定 JSON 键集无效（不接受版本/父版等额外字面）")
    _require(doc["schema"] == BINDINGS_SCHEMA
             and doc["trade_date"] == trade_date.isoformat()
             and doc["cutoff_at"] == cutoff_at.isoformat()
             and doc["read_semantics"] == READ_SEMANTICS_PHASE1A,
             "绑定 JSON schema/日期/cutoff/semantics 不符")

    def bound_or_none(item: Any, what: str) -> BoundPinnedAsset | None:
        if item is None:
            return None
        _require(isinstance(item, dict) and set(item) == {
            "pinned_version_ref", "expected_content_digest"},
            f"{what} 绑定键集无效")
        return _bound(item["pinned_version_ref"],
                      item["expected_content_digest"], what)

    m05 = bound_or_none(doc["m05"], "M05")
    _require(m05 is not None, "绑定 JSON m05 不得为 null")
    targets_doc = doc["targets"]
    _require(targets_doc is None or isinstance(targets_doc, list),
             "targets 必须为 null 或 list")
    targets = None if targets_doc is None else tuple(targets_doc)
    _require(isinstance(doc["candidates"], list), "candidates 必须为 list")
    candidates = []
    for item in doc["candidates"]:
        _require(isinstance(item, dict) and set(item) == {
            "representative_root_id", "m06", "m07"}, "候选绑定键集无效")
        rep = item["representative_root_id"]
        _require(isinstance(rep, str) and bool(rep.strip()), "候选代表根缺失")
        candidates.append(CandidateInputBinding(
            rep, bound_or_none(item["m06"], f"M06 root={rep}"),
            bound_or_none(item["m07"], f"M07 root={rep}")))
    try:
        Stage3InputBindings(m05, tuple(candidates))  # 重复根/ref 前置拒识
    except ValueError as exc:
        raise Stage3Blocked(f"绑定 JSON 重复/无效: {exc}") from exc
    return _InputSource(
        "explicit_bindings", m05, tuple(candidates), targets, True,
        {"kind": "explicit_bindings", "path": str(path), "bytes": size,
         "sha256": sha, "schema": BINDINGS_SCHEMA,
         "candidate_count": len(candidates)})


# ---------------------------------------------------------------------------
# 集合严格组装与对账
# ---------------------------------------------------------------------------

def _select_bindings(source: _InputSource, candidate_set: FixedCandidateSet,
                     targets: tuple[str, ...] | None) -> Stage3InputBindings:
    reps = [c.representative_root_id for c in candidate_set.candidates]
    _require(all(isinstance(r, str) and bool(r.strip()) for r in reps)
             and len(reps) == len(set(reps)),
             "M05 候选代表根缺失/重复，无法 1-1 组装")
    eligible = {c.representative_root_id for c in candidate_set.candidates
                if c.identity_classification in _ELIGIBLE}
    if targets is not None:
        _require(all(isinstance(t, str) and bool(t.strip()) for t in targets)
                 and len(targets) == len(set(targets)), "targets 缺失/重复")
        _require(set(targets) <= set(reps),
                 f"targets 越出 M05 候选集: {sorted(set(targets) - set(reps))}")
    selected = eligible if targets is None else eligible & set(targets)
    by_rep = {c.representative_root_id: c for c in source.candidates}
    if source.kind == "stage2_reconciliation":
        _require(set(by_rep) == eligible,
                 "阶段2最终集与真读 M05 eligible 集不相等: "
                 f"missing={sorted(eligible - set(by_rep))} "
                 f"extra={sorted(set(by_rep) - eligible)}")
    else:
        _require(set(by_rep) == selected,
                 "显式绑定集必须与选中 eligible 集精确相等（子集只带子集）: "
                 f"missing={sorted(selected - set(by_rep))} "
                 f"extra={sorted(set(by_rep) - selected)}")
    # 绑定顺序跟 M05 候选顺序，确定性且与对账逐候选同序。
    return Stage3InputBindings(
        source.m05, tuple(by_rep[r] for r in reps if r in selected))


def _readback_summary(readback: Any) -> Any:
    if readback is None:
        return None
    payload = readback.payload_view
    return {
        "read_status": _value(readback.read_status),
        "save_status": _value(readback.save_status),
        "pinned_version_ref": readback.pinned_version_ref,
        "artifact_status": _value(readback.artifact_status),
        "publish_eligibility": _value(readback.publish_eligibility),
        "descriptor": _jsonable(readback.descriptor),
        "payload_type": type(payload).__name__ if payload is not None else None,
        "payload_run_id": getattr(payload, "run_id", None),
        "payload_content_digest": getattr(payload, "content_digest", None),
        "diagnostics": _jsonable(readback.diagnostics),
    }


def _candidate_rows(candidate_set: FixedCandidateSet,
                    bindings: Stage3InputBindings,
                    targets: tuple[str, ...] | None,
                    batch: Any) -> tuple[list[dict[str, Any]], list[Any]]:
    by_rep = {c.representative_root_id: c for c in bindings.candidates}
    decisions: dict[str, Any] = {}
    unmapped = []
    for decision in batch.decisions if batch is not None else ():
        snap = decision.scope_snapshot
        if snap is not None and snap.representative_root_id not in decisions:
            decisions[snap.representative_root_id] = decision
        else:
            unmapped.append(decision)
    rows = []
    for c in candidate_set.candidates:
        rep = c.representative_root_id
        selected = targets is None or rep in set(targets)
        bound = by_rep.get(rep)
        decision = decisions.get(rep)

        def asset(module: str) -> dict[str, Any]:
            item = getattr(bound, module) if bound is not None else None
            if item is not None:
                return {"pinned_version_ref": item.pinned_version_ref,
                        "expected_content_digest": item.expected_content_digest,
                        "skip_reason": None}
            if c.identity_classification is IdentityClassification.LIVE_EXISTING:
                reason = "SKIPPED_LIVE_EXISTING_NO_M06_M07_READ"
            elif not selected:
                reason = "NOT_SELECTED_EXPLICIT_SUBSET"
            elif c.identity_classification is IdentityClassification.BLOCKED:
                reason = "M05_BLOCKED_NO_M06_M07_BINDING"
            elif bound is None:
                reason = "NO_BINDING_FOR_SELECTED_CANDIDATE"
            else:
                reason = "BINDING_REF_NOT_SUPPLIED"
            return {"pinned_version_ref": None, "expected_content_digest": None,
                    "skip_reason": reason}

        if decision is not None:
            outcome = {
                "decision_id": decision.decision_id,
                "matched_matrix_row": _value(decision.matched_matrix_row),
                "adjudication_disposition": _value(
                    decision.adjudication_disposition),
                "mainline_decision": _value(decision.mainline_decision),
                "one_day_tour_decision": _value(decision.one_day_tour_decision),
                "recommendation_action": _value(decision.recommendation_action),
                "candidate_status": _value(decision.candidate_status),
                "decision_reason_codes": list(decision.decision_reason_codes),
                "summary_rationale": decision.summary_rationale,
                "decision_m06_pinned_version_ref":
                    decision.m06_pinned_version_ref,
                "decision_m07_pinned_version_ref":
                    decision.m07_pinned_version_ref,
                "logic_evidence_ref": _jsonable(decision.logic_evidence_ref),
                "market_evidence_ref": _jsonable(decision.market_evidence_ref),
                "diagnostics": _jsonable(decision.diagnostics),
                "no_decision_reason": None,
            }
        else:
            outcome = {
                "decision_id": None, "matched_matrix_row": None,
                "adjudication_disposition": None, "mainline_decision": None,
                "one_day_tour_decision": None, "recommendation_action": None,
                "candidate_status": None, "decision_reason_codes": [],
                "summary_rationale": None,
                "decision_m06_pinned_version_ref": None,
                "decision_m07_pinned_version_ref": None,
                "logic_evidence_ref": None, "market_evidence_ref": None,
                "diagnostics": [],
                "no_decision_reason": (
                    "NOT_SELECTED_EXPLICIT_SUBSET" if not selected else
                    "EXPLICIT_EMPTY_TARGETS" if targets == () else
                    "BATCH_WITHOUT_CANDIDATE_DECISION"),
            }
        rows.append({
            "representative_root_id": rep,
            "member_root_ids": list(c.member_root_ids),
            "identity_classification": _value(c.identity_classification),
            "resolved_mainline_id": c.resolved_mainline_id,
            "downstream_dispatch_eligibility": _value(
                c.downstream_dispatch_eligibility),
            "selected": selected,
            "m06": asset("m06"), "m07": asset("m07"),
            **outcome,
        })
    return rows, unmapped


def _counts(values: Sequence[Any]) -> dict[str, int]:
    return dict(sorted(Counter(str(v) for v in values).items()))


def run_stage3(*, run_id: str, output_path: Path,
               correlation_id: str | None = None, schema: str = SCHEMA,
               reconciliation_path: Path = RECONCILIATION_PATH,
               manifest_path: Path | None = MANIFEST_PATH,
               bindings_path: Path | None = None,
               target_representative_root_ids: Sequence[str] | None = None,
               persist_to_m12: bool = True, purpose: str = PURPOSE,
               trade_date: date = TRADE_DATE, cutoff_at: datetime = CUTOFF_AT,
               service: Any = None, repository: Any = None,
               pgpassfile: str | None = DEFAULT_PGPASSFILE) -> Stage3RunResult:
    """正式/子集/新 refs 同一入口；无手填 adjudication_version 参数。"""
    _require(bool(run_id.strip()), "run_id 必须非空")
    _require(schema != "public", "阶段3拒绝写 public")
    _require(trade_date == TRADE_DATE and cutoff_at == CUTOFF_AT,
             "阶段3只跑 2026-12-03 全链 cutoff 字面")
    started = time.monotonic()
    source = (load_explicit_bindings(bindings_path, trade_date=trade_date,
                                     cutoff_at=cutoff_at)
              if bindings_path is not None else
              load_reconciliation_bindings(
                  reconciliation_path, manifest_path=manifest_path,
                  trade_date=trade_date, cutoff_at=cutoff_at))
    cli_targets = (None if target_representative_root_ids is None
                   else tuple(target_representative_root_ids))
    if source.has_targets and cli_targets is not None:
        _require(cli_targets == source.targets,
                 "CLI targets 与绑定 JSON targets 不符，拒绝运行时拼凑")
    targets = source.targets if source.has_targets else cli_targets

    if repository is None and service is None:
        repository = bootstrap_m12(schema=schema, shape=STAGE1_SHAPE,
                                   pgpassfile=pgpassfile, **M12_CONNECT_PARAMS)
    if service is None:
        service = M12Service(repository)
    _require(repository is None or repository.schema == schema,
             "注入 repository schema 与运行 schema 不符")
    before = ({"row_counts": repository.acceptance_row_counts(),
               "budget": _jsonable(repository.check_budget())}
              if repository is not None else
              {"state": "NOT_RUN", "reason": "注入 service 未带 repository"})
    context = make_m08_context(run_id=run_id, correlation_id=correlation_id,
                               trade_date=trade_date, cutoff_at=cutoff_at,
                               purpose=purpose)

    # 先真读 M05 核集合，再建本次最终适配器；集合不符在引擎/写库前停。
    preload = M12M08ReadAdapter(
        service, context=context, bindings=Stage3InputBindings(source.m05))
    m05_read = preload.read_pinned_m05_candidate_set(
        pinned_version_ref=source.m05.pinned_version_ref, purpose=purpose)
    _require(m05_read.read_status is ArtifactStatus.COMPLETE
             and m05_read.candidate_set is not None,
             "M05 真读未通过，装配前置停: "
             + json.dumps(_jsonable(m05_read.diagnostics), ensure_ascii=False))
    candidate_set = m05_read.candidate_set
    assert candidate_set is not None
    bindings = _select_bindings(source, candidate_set, targets)
    reader = M12M08ReadAdapter(service, context=context, bindings=bindings)
    saver = M12M08SaveAdapter(service, context=context, bindings=bindings,
                               read_adapter=reader)
    request = MainlineAdjudicationRequest(
        trade_date=trade_date, cutoff_at=cutoff_at, run_id=run_id,
        purpose=purpose, m05_pinned_version_ref=source.m05.pinned_version_ref,
        candidate_eval_bindings=bindings.candidate_eval_bindings(),
        target_representative_root_ids=targets,
        read_semantics=READ_SEMANTICS_PHASE1A,
        adjudication_version=None, persist_to_m12=persist_to_m12)
    output = run_m08_mainline_adjudication(
        request, m12_read_port=reader,
        m12_handover_port=saver if persist_to_m12 else None)
    batch = output.batch_result
    rows, unmapped = _candidate_rows(candidate_set, bindings, targets, batch)

    failures: list[str] = []
    if batch is None:
        failures.append("M08_BATCH_NONE")
    if persist_to_m12 and output.save_status is not SaveStatus.SAVED:
        failures.append("M08_SAVE_NOT_SAVED")
    if persist_to_m12 and saver.last_readback is None:
        failures.append("M08_READBACK_MISSING")
    if unmapped:
        failures.append("M08_UNMAPPED_DECISIONS")

    decisions = batch.decisions if batch is not None else ()
    present_rows = {d.matched_matrix_row.value for d in decisions
                    if d.matched_matrix_row is not None}
    queue = batch.review_queue_proposals if batch is not None else ()
    summary = {
        "m05_candidate_count": len(candidate_set.candidates),
        "identity_counts": _counts(
            [c.identity_classification.value for c in candidate_set.candidates]),
        "selected_count": sum(r["selected"] for r in rows),
        "bound_candidate_count": len(bindings.candidates),
        "upstream_ref_count": len(bindings.upstream_pinned_refs()),
        "decision_count": len(decisions),
        "daily_row_count": len(batch.daily_row_projections) if batch else 0,
        "review_queue_count": len(queue),
        "matrix_row_counts": _counts(
            [d.matched_matrix_row.value if d.matched_matrix_row else "NONE"
             for d in decisions]),
        "uncovered_matrix_rows": [r.value for r in MatrixRowId
                                  if r.value not in present_rows],
        "disposition_counts": _counts(
            [d.adjudication_disposition.value for d in decisions]),
        "candidate_status_counts": _counts(
            [d.candidate_status.value for d in decisions]),
        "mainline_decision_counts": _counts(
            [d.mainline_decision.value if d.mainline_decision else "NONE"
             for d in decisions]),
        "one_day_tour_decision_counts": _counts(
            [d.one_day_tour_decision.value if d.one_day_tour_decision else "NONE"
             for d in decisions]),
        "reason_code_counts": _counts(
            [code for d in decisions for code in d.decision_reason_codes]),
        "diagnostic_code_counts": _counts(
            [d.code for d in decisions for d in d.diagnostics]
            + [d.code for d in (batch.diagnostics if batch else ())]),
        "batch_status": _value(batch.artifact_status) if batch else None,
        "job_status": _value(output.job_status),
        "save_status": _value(output.save_status),
        "idempotent_reused": getattr(saver.last_receipt, "idempotent_reused",
                                     None),
        "persisted_at": _jsonable(getattr(saver.last_receipt, "persisted_at",
                                          None)),
    }
    after = ({"row_counts": repository.acceptance_row_counts(),
              "budget": _jsonable(repository.check_budget())}
             if repository is not None else
             {"state": "NOT_RUN", "reason": "注入 service 未带 repository"})
    document = {
        "stage": "e2e-stage3", "run_id": run_id,
        "correlation_id": context.correlation_id,
        "trade_date": trade_date.isoformat(), "cutoff_at": cutoff_at.isoformat(),
        "schema": schema, "read_semantics": READ_SEMANTICS_PHASE1A,
        "purpose": purpose, "principal_id": "M08",
        "persist_to_m12": persist_to_m12,
        "input_source": _jsonable(source.state),
        "targets": None if targets is None else list(targets),
        "m05": {
            "pinned_version_ref": source.m05.pinned_version_ref,
            "expected_content_digest": source.m05.expected_content_digest,
            "candidate_set_version": candidate_set.candidate_set_version,
            "artifact_status": _value(candidate_set.artifact_status),
            "publish_eligibility": _value(candidate_set.publish_eligibility),
            "descriptor": _jsonable(preload.verified_descriptors.get(
                source.m05.pinned_version_ref)),
            "counts": summary["identity_counts"],
        },
        "bindings": _jsonable(bindings),
        "batch": None if batch is None else {
            "adjudication_version": batch.adjudication_version,
            "content_digest": batch.content_digest,
            "digest_schema_version": batch.digest_schema_version,
            "rule_version": batch.rule_version,
            "m05_pinned_version_ref": batch.m05_pinned_version_ref,
            "m05_candidate_set_version": batch.m05_candidate_set_version,
            "artifact_status": _value(batch.artifact_status),
            "digest_publish_eligibility": _value(
                batch.digest_publish_eligibility),
            "publish_eligibility": _value(batch.publish_eligibility),
            "job_status": _value(output.job_status),
            "save_status": _value(output.save_status),
            "pinned_version_ref": output.pinned_version_ref,
            "diagnostics": _jsonable(batch.diagnostics),
            "handover_diagnostics": _jsonable(output.handover_diagnostics),
            "m12_receipt": _jsonable(saver.last_receipt),
            "m08_receipt": _jsonable(saver.last_m08_receipt),
            "readback": _readback_summary(saver.last_readback),
            "daily_row_projections": _jsonable(batch.daily_row_projections),
            "review_queue_proposals": _jsonable(queue),
            "unmapped_decisions": _jsonable(unmapped),
        },
        "batch_none_diagnostics": (_jsonable(output.handover_diagnostics)
                                   if batch is None else []),
        "candidates": rows,
        "summary": summary,
        "row_counts_and_budget": {"before": before, "after": after},
        "timings_seconds": {"total": time.monotonic() - started},
        "failures": failures,
        "not_run": [
            {"item": "formal_s_leg", "state": "NOT_RUN",
             "reason": "正式语义 S 腿不启用"},
            {"item": "handover_edges", "state": "NOT_RUN",
             "reason": "首轮空边加披露；边未签发、未落库，现行 PA7 与 C4 不等价"},
            {"item": "stale_marking", "state": "UNKNOWN",
             "reason": "stale/生效选择/分析师合并后置，不发明规则"},
            {"item": "retention_o07", "state": "UNKNOWN",
             "reason": "保留期/O-07/审核端协议后置"},
            {"item": "pit", "state": "NOT_RUN", "reason": "CURRENT_READ"},
            {"item": "dump_and_restore_drill", "state": "NOT_RUN",
             "reason": "装配根不做 dump；出口手工 dump 另行执行并单独校验"},
        ],
        "disclosures": [
            "CURRENT_READ; not PIT",
            "正式 S 腿 NOT_ENABLED；研究产物永不进 M08 正式消费",
            "parameter_version=None 不在 descriptor/保存行，只能靠 verifier/适配层约束",
            "handover_edges 空加 HANDOVER_EDGES_NOT_ISSUED_STAGE3；不宣称已核交接边",
            "队列随批次逻辑投影；入队不等于确认/批准/生效，ESTABLISHED 不自动生效",
            "空队列/未覆盖矩阵行如实报告；不伪造上游凑行",
            "M08 不分配 mainline_id、不写 Registry/Live/Scope、不触发 AP-R6 CMD",
            "public 只只读核行数，装配根不对 public bootstrap/ensure",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    return Stage3RunResult(
        run_id=run_id, output_path=output_path, failures=tuple(failures),
        batch_status=_value(batch.artifact_status) if batch else None,
        save_status=_value(output.save_status),
        pinned_version_ref=output.pinned_version_ref,
        adjudication_version=batch.adjudication_version if batch else None,
        content_digest=batch.content_digest if batch else None)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AlphaPilot 阶段3 M08 内部验收装配根")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--correlation-id")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--schema", default=SCHEMA)
    parser.add_argument("--reconciliation", type=Path,
                        default=RECONCILIATION_PATH)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--bindings-json", type=Path,
                        help="显式新 refs 绑定 JSON；给定后不读阶段2原件")
    parser.add_argument("--target", action="append", dest="targets",
                        help="显式子集代表根，可重复")
    parser.add_argument("--empty-targets", action="store_true",
                        help="显式空子集")
    parser.add_argument("--no-persist", action="store_true",
                        help="只算不保存（M12 读审计仍按真读口执行）")
    args = parser.parse_args(argv)
    if args.empty_targets and args.targets:
        parser.error("--empty-targets 与 --target 不得同用")
    targets = () if args.empty_targets else args.targets
    result = run_stage3(
        run_id=args.run_id, correlation_id=args.correlation_id,
        output_path=args.output, schema=args.schema,
        reconciliation_path=args.reconciliation, manifest_path=args.manifest,
        bindings_path=args.bindings_json,
        target_representative_root_ids=targets,
        persist_to_m12=not args.no_persist)
    print(json.dumps(_jsonable(result), ensure_ascii=False, sort_keys=True))
    return 0 if not result.failures else 2


if __name__ == "__main__":
    sys.exit(main())
