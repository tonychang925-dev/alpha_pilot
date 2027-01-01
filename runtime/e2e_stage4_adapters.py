"""AlphaPilot 阶段4适配层（包 E）：原件链取版、版本派生、逐字段回读。

依据：派单 #15 7685077666、Mira 批复 7685895145、补批 7686058926、
合同形状确认 7686719373、实施规格包 E / §3.2。

取版纪律（B4-12）：M02 复合与 000001.SZ 硬锚只从 m01 manifest 核
字节+SHA-256 后、manifest 内登记条目与固定字节/SHA 全等的
``reconciliation-m01-b.json`` 取（receipt + readback.descriptor 交叉），
再经同一 M12Service pinned 读核 descriptor/digest；M08 ref 只从固定
字节/SHA 的阶段3 manifest 取并核库内 digest；M05/M06/M07 只从 M08
descriptor 的 ``upstream_pinned_refs`` 绑定集取版（ref 字面只作
producer/kind 路由，身份以 pinned 读回的 descriptor 为准，逐件核
类别/权威/生产者/kind/SAVED/交易日/plan 恒 None）；RS-05 只认登记
固定 snapshot version。禁扫库挑版、禁 latest/current、禁研究 kind 与
绑定集外 ref。样本计数（2334/768/772 等）是 CURRENT_READ 实测锚，
本模块不把它们硬编码为判据；集合只认绑定集自身的 1-1 闭合。

版本派生（B4-13）：适配层先以 M14 主体经同一 M12Service 逐 ref 真读
核心与硬锚 descriptor，只取已核 ref/digest 派生 result_set_version，
不核边、不保留 projection 作装配证据（M14 随后独立重读、逐槽核边
并重算，不符整集 BLOCKED 零 CW）；CW 保存后以 M13 主体真读 CW，由
根 ref/digest、manifest 已保存核心与硬锚 audit 组 anchors 派生
requested_report_version（M13 独立重读全部资产后重算）。调用方不得
手填版本；run_id 恒不进自然键。

逐字段回读（B4-14）不能只用 ``==``：exact 类型、dataclass 字段、
tuple/list、Decimal 原值与标度、aware datetime 瞬间与微秒、bytes、
enum、None 逐项核。唯一允许漂移是 ``MappingProxyType`` 解码为普通
dict，且只在 ``recipe_parameters`` 与 ``structured_payload`` 的
Mapping 面；键、值、嵌套类型仍逐项全等。

事务诚实边界：现 repository 单 SELECT 是隐式事务单语句原子行快照，
不是 REPEATABLE READ；不可变触发器封改写面，签发/保存前/回读三处
digest 全核。本模块不宣称跨资产一致快照。
"""

from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
import hashlib
import json
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping

from core.contracts.m05 import ArtifactStatus, SaveStatus
from core.contracts.m12 import (
    AssetCategory, AuthorityClass, ExecutionContext, OperationChannel,
    PinnedAssetReadRequest, SnapshotDomain,
)
from core.contracts.m13 import AudienceView, PinnedRefDigestAnchor
from core.contracts.m14 import DeclaredNodeRole, PostMarketReviewResultSet
from engines.support_engine.stage4_identity import (
    derive_report_version, derive_result_set_version,
    rs05_snapshot_version_for_date,
)
from runtime import e2e_stage4_registry as REG
from runtime.formal_db_invariants import (
    FORMAL_DB_BASELINE_20261228,
    FormalDbBaseline,
    SideEffectFailureKind,
    evaluate_side_effects,
    read_formal_db_state,
    read_wr_asset_count,
)

KB = Path("/Users/admin/Documents/ai-theme-knowledge/project-control")
M01_MANIFEST_PATH = KB / "alphapilot-stage2-fix/m01-manifest-20261213.json"
M01_MANIFEST_BYTES = 1896
M01_MANIFEST_SHA256 = (
    "72b94a24e28bb2fee7d6a02090031e9041e8ce3ba1fc302ac91ea579955a615e")
RECONCILIATION_PATH = KB / "alphapilot-stage2-fix/reconciliation-m01-b.json"
RECONCILIATION_BYTES = 108210184
RECONCILIATION_SHA256 = (
    "0f4b09108a34013060c12f8b47fe2e0c5c07627de27ebdb45eb43812e32d2908")
STAGE3_MANIFEST_PATH = KB / "alphapilot-stage3/stage3-manifest-20261214.json"
STAGE3_MANIFEST_BYTES = 3466
STAGE3_MANIFEST_SHA256 = (
    "b9a15ded268543980a3c3ea75c6ecc1fae9ffdcc68f2422230066ef83de984e0")
PURPOSE = "E2E_STAGE4_20261203_INTERNAL"
FORMAL_SCHEMA = "e2e_20261203_internal"
DAILY_MANIFEST_SCHEMA = "AP-RECAP-DAILY-MANIFEST-v1"
THEME_FUND_SNAPSHOT_SCHEMA = "AP-RECAP-THEME-FUND-SNAPSHOT-v1"
THEME_FUND_SCOPE_ID = "SUBJECT_STOCK_DAILY_SNAPSHOT_FULL_MEMBERS"
THEME_FUND_RANKING_UNIVERSE_ID = "OFFICIAL_L1_CATALOG_SNAPSHOT_FULL_MEMBERS"

_DIGEST_RE = re.compile(r"[0-9a-f]{64}\Z")
_CORE = (AssetCategory.CORE_AUTHORITATIVE,
         AuthorityClass.CORE_AUTHORITATIVE_RESEARCH)
# M08 绑定集封闭路由表：ref 字面只路由，descriptor 才是身份真源。
_UPSTREAM_KINDS = {
    ("M05", "FIXED_CANDIDATE_SET"): "M05_FIXED_CANDIDATES",
    ("M06", "INDUSTRY_LOGIC_EVALUATION"): "M06_INDUSTRY_LOGIC",
    ("M07", "MARKET_RECOGNITION_RESULT"): "M07_MARKET_RECOGNITION",
}


class Stage4Blocked(RuntimeError):
    """装配前置/回读 fail-closed：原件、绑定、集合或回读不符，不猜版。"""


class SideEffectCheckFailed(Stage4Blocked):
    """副作用检查失败，明确区分口径过期（BASELINE_STALE）与真副作用（REAL_SIDE_EFFECT）。"""

    def __init__(
        self,
        message: str,
        *,
        failure_kind: SideEffectFailureKind,
        stale_diffs: tuple[str, ...] = (),
        side_effect_diffs: tuple[str, ...] = (),
        baseline_tag: str = FORMAL_DB_BASELINE_20261228.baseline_tag,
    ) -> None:
        super().__init__(message)
        self.failure_kind = failure_kind
        self.stale_diffs = stale_diffs
        self.side_effect_diffs = side_effect_diffs
        self.baseline_tag = baseline_tag


@dataclass(frozen=True)
class Stage4Bindings:
    m02_composite_ref: str
    hard_anchor_ref: str
    m08_ref: str
    m05_ref: str
    m06_refs_by_scope: tuple[tuple[str, str], ...]
    m07_refs_by_scope: tuple[tuple[str, str], ...]
    rs05_snapshot_version: str


def _require(condition: Any, message: str) -> None:
    if not condition:
        raise Stage4Blocked(message)


def _sha256_file(path: Path) -> tuple[int, str]:
    digest, size = hashlib.sha256(), 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def _checked_json(path: Path, size: int, sha: str, what: str) -> Any:
    _require(path.is_file(), f"{what} 原件不存在: {path}")
    actual = _sha256_file(path)
    _require(actual == (size, sha),
             f"{what} 字节/SHA-256 不符，停: {actual} != {(size, sha)}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Stage4Blocked(f"{what} 不可解析: {exc}") from exc


def make_context(principal: Any, *, run_id: str, correlation_id: str,
                 trade_date: date, cutoff_at: datetime,
                 purpose: str = PURPOSE, plan: bool = True) -> ExecutionContext:
    return ExecutionContext(
        run_id, correlation_id, principal, principal.principal_id,
        principal.caller_kind, REG.EXECUTION_MODE, trade_date, cutoff_at,
        REG.READ_SEMANTICS, purpose,
        REG.PLAN_ID if plan else None, REG.PLAN_VERSION if plan else None)


def read_pinned_checked(service: Any, context: ExecutionContext, ref: str, *,
                        category: AssetCategory, authority: AuthorityClass,
                        producer: str, kind: str,
                        plan: tuple[str, str] | None = None,
                        expected_digest: str | None = None) -> Any:
    """真 pinned 读 + 回声/SAVED/descriptor 身份核；不核边、不留证据。"""
    result = service.read_pinned_asset(PinnedAssetReadRequest(
        context, OperationChannel.READ_PINNED, ref, category, authority,
        producer, kind, plan[0] if plan else None,
        plan[1] if plan else None, False))
    d = result.descriptor
    _require(result.read_status is ArtifactStatus.COMPLETE
             and result.save_status is SaveStatus.SAVED
             and result.pinned_version_ref == ref and d is not None
             and result.payload_view is not None,
             f"pinned 读未 COMPLETE/SAVED: {ref} "
             f"{result.read_status} {[x.code for x in result.diagnostics]}")
    _require((d.asset_category, d.authority_class, d.producer_module,
              d.artifact_kind, d.pinned_version_ref, d.trade_date,
              d.read_semantics) == (category, authority, producer, kind, ref,
                                    context.trade_date, REG.READ_SEMANTICS),
             f"descriptor 身份不符: {ref}")
    _require(_DIGEST_RE.fullmatch(d.content_digest or "") is not None,
             f"descriptor digest 非 64 位小写十六进制: {ref}")
    if expected_digest is not None:
        _require(d.content_digest == expected_digest,
                 f"descriptor digest 与原件不符: {ref}")
    return result


def _upstream_plan_none(descriptor: Any) -> None:
    _require((descriptor.plan_id, descriptor.plan_version,
              descriptor.scope_tag) == (None, None, None),
             f"上游 plan 三字段须恒 None: {descriptor.pinned_version_ref}")


def _m02_ref_from_reconciliation(doc: Any, *, kind: str, target: str,
                                 trade_date: date) -> tuple[str, str]:
    """assets 内恰一件，receipt + readback.descriptor 全交叉（B4-12）。"""
    _require(isinstance(doc, dict) and isinstance(doc.get("assets"), list),
             "reconciliation assets 缺失")
    rows = [a for a in doc["assets"] if isinstance(a, dict)
            and a.get("producer_module") == "M02"
            and a.get("artifact_kind") == kind]
    _require(len(rows) == 1, f"M02 {kind} 在对账原件内须恰一件，得 {len(rows)}")
    row = rows[0]
    ref, digest = row.get("pinned_version_ref"), row.get("content_digest")
    _require(isinstance(ref, str) and bool(ref.strip())
             and isinstance(digest, str)
             and _DIGEST_RE.fullmatch(digest) is not None,
             f"M02 {kind} ref/digest 形状不符")
    _require(row.get("save_status") == "SAVED"
             and row.get("trade_date") == trade_date.isoformat(),
             f"M02 {kind} 行状态/交易日不符")
    receipt, readback = row.get("receipt"), row.get("readback")
    _require(isinstance(receipt, dict) and isinstance(readback, dict),
             f"M02 {kind} receipt/readback 缺失")
    _require(receipt.get("save_status") == "SAVED"
             and receipt.get("pinned_version_ref") == ref
             and receipt.get("echoed_content_digest") == digest,
             f"M02 {kind} receipt 与行 ref/digest 不符")
    _require(readback.get("read_status") == "COMPLETE"
             and readback.get("save_status") == "SAVED"
             and readback.get("pinned_version_ref") == ref
             and readback.get("payload_content_digest") == digest,
             f"M02 {kind} readback 与行 ref/digest 不符")
    d = readback.get("descriptor")
    _require(isinstance(d, dict), f"M02 {kind} readback.descriptor 缺失")
    for name, expected in (
            ("producer_module", "M02"), ("artifact_kind", kind),
            ("pinned_version_ref", ref), ("content_digest", digest),
            ("target_scope_key", target),
            ("trade_date", trade_date.isoformat()),
            ("read_semantics", REG.READ_SEMANTICS),
            ("plan_id", None), ("plan_version", None), ("scope_tag", None)):
        _require(name in d and d[name] == expected,
                 f"M02 {kind} descriptor.{name}={d.get(name)!r} != {expected!r}")
    return ref, digest


def load_stage4_bindings(service: Any, *, context: ExecutionContext,
                         m01_manifest_path: Path = M01_MANIFEST_PATH,
                         reconciliation_path: Path = RECONCILIATION_PATH,
                         stage3_manifest_path: Path = STAGE3_MANIFEST_PATH,
                         ) -> Stage4Bindings:
    bindings, _state = load_stage4_bindings_with_state(
        service, context=context, m01_manifest_path=m01_manifest_path,
        reconciliation_path=reconciliation_path,
        stage3_manifest_path=stage3_manifest_path)
    return bindings


def load_stage4_bindings_with_state(
        service: Any, *, context: ExecutionContext,
        m01_manifest_path: Path = M01_MANIFEST_PATH,
        reconciliation_path: Path = RECONCILIATION_PATH,
        stage3_manifest_path: Path = STAGE3_MANIFEST_PATH,
        ) -> tuple[Stage4Bindings, dict[str, Any]]:
    """原件链取版全程；任一不符 Stage4Blocked，零扫库、零 latest。"""
    _require(context.verified_caller_principal == REG.M14_M12_PRINCIPAL,
             "取版主体须为登记 M14 主体")
    trade_date = context.trade_date
    manifest = _checked_json(m01_manifest_path, M01_MANIFEST_BYTES,
                             M01_MANIFEST_SHA256, "m01 manifest")
    entry = (manifest.get("files") or {}).get("reconciliation-m01-b.json") \
        if isinstance(manifest, dict) else None
    _require(isinstance(entry, dict)
             and (entry.get("bytes"), entry.get("sha256"))
             == (RECONCILIATION_BYTES, RECONCILIATION_SHA256),
             "m01 manifest 内 reconciliation-m01-b 登记与固定字节/SHA 不符")
    doc = _checked_json(reconciliation_path, RECONCILIATION_BYTES,
                        RECONCILIATION_SHA256, "reconciliation-m01-b")
    for name, expected in (("stage", "e2e-stage2"),
                           ("trade_date", trade_date.isoformat()),
                           ("cutoff_at", context.cutoff_at.isoformat()),
                           ("schema", FORMAL_SCHEMA),
                           ("read_semantics", REG.READ_SEMANTICS),
                           ("failures", [])):
        _require(isinstance(doc, dict) and doc.get(name) == expected,
                 f"reconciliation {name} 不符")
    composite_ref, composite_digest = _m02_ref_from_reconciliation(
        doc, kind="MARKET_ENVIRONMENT_COMPOSITE", target="MARKET_WIDE",
        trade_date=trade_date)
    hard_ref, hard_digest = _m02_ref_from_reconciliation(
        doc, kind="EQUITY_DAILY_ANCHOR_SNAPSHOT",
        target=REG.HARD_ANCHOR_STOCK_ID, trade_date=trade_date)
    _require((doc.get("hard_anchors") or {}).get("pinned_version_ref")
             == composite_ref, "hard_anchors.pinned_version_ref 与复合 ref 不符")
    del doc  # 原件约 108MB；提取两 ref 后释放全量结构
    for ref, digest, kind, target in (
            (composite_ref, composite_digest, "MARKET_ENVIRONMENT_COMPOSITE",
             "MARKET_WIDE"),
            (hard_ref, hard_digest, "EQUITY_DAILY_ANCHOR_SNAPSHOT",
             REG.HARD_ANCHOR_STOCK_ID)):
        d = read_pinned_checked(
            service, context, ref, category=_CORE[0], authority=_CORE[1],
            producer="M02", kind=kind, expected_digest=digest).descriptor
        _require(d.target_scope_key == target, f"M02 target 不符: {ref}")
        _upstream_plan_none(d)

    stage3 = _checked_json(stage3_manifest_path, STAGE3_MANIFEST_BYTES,
                           STAGE3_MANIFEST_SHA256, "stage3 manifest")
    _require(isinstance(stage3, dict)
             and stage3.get("trade_date") == trade_date.isoformat()
             and stage3.get("read_semantics") == REG.READ_SEMANTICS,
             "stage3 manifest 交易日/语义不符")
    m08_ref = stage3.get("m08_pinned_version_ref")
    _require(isinstance(m08_ref, str) and bool(m08_ref.strip()),
             "stage3 manifest 无 m08_pinned_version_ref")
    m08 = read_pinned_checked(
        service, context, m08_ref, category=_CORE[0], authority=_CORE[1],
        producer="M08", kind="MAINLINE_ESTABLISHMENT_ADJUDICATION",
        expected_digest=stage3.get("m08_content_digest"))
    _upstream_plan_none(m08.descriptor)
    upstream = tuple(m08.descriptor.upstream_pinned_refs)
    _require(bool(upstream) and len(set(upstream)) == len(upstream),
             "M08 upstream_pinned_refs 空或重复")
    by_node: dict[str, dict[str, str]] = {n: {} for n in _UPSTREAM_KINDS.values()}
    for ref in upstream:
        parts = ref.split(":", 4)
        _require(len(parts) == 5 and parts[0] == "m12"
                 and parts[1] == "CORE_AUTHORITATIVE"
                 and (parts[2], parts[3]) in _UPSTREAM_KINDS,
                 f"M08 绑定集外/研究/未知 ref，整集停: {ref}")
        node = _UPSTREAM_KINDS[(parts[2], parts[3])]
        d = read_pinned_checked(
            service, context, ref, category=_CORE[0], authority=_CORE[1],
            producer=parts[2], kind=parts[3]).descriptor
        _upstream_plan_none(d)
        _require(d.target_scope_key not in by_node[node],
                 f"{node} target 重复/多版: {d.target_scope_key}")
        by_node[node][d.target_scope_key] = ref
    _require(set(by_node["M05_FIXED_CANDIDATES"]) == {"MARKET_WIDE"},
             "M08 绑定集 M05 须恰 MARKET_WIDE 一件")
    _require(bool(by_node["M06_INDUSTRY_LOGIC"])
             and set(by_node["M06_INDUSTRY_LOGIC"])
             == set(by_node["M07_MARKET_RECOGNITION"]),
             "M06 正式与 M07 最终 target 集不 1-1")
    bindings = Stage4Bindings(
        composite_ref, hard_ref, m08_ref,
        by_node["M05_FIXED_CANDIDATES"]["MARKET_WIDE"],
        tuple(sorted(by_node["M06_INDUSTRY_LOGIC"].items())),
        tuple(sorted(by_node["M07_MARKET_RECOGNITION"].items())),
        REG.RS05_SNAPSHOT_VERSION)
    state = {
        "m01_manifest": {"path": str(m01_manifest_path),
                         "bytes": M01_MANIFEST_BYTES,
                         "sha256": M01_MANIFEST_SHA256},
        "reconciliation": {"path": str(reconciliation_path),
                           "bytes": RECONCILIATION_BYTES,
                           "sha256": RECONCILIATION_SHA256},
        "stage3_manifest": {"path": str(stage3_manifest_path),
                            "bytes": STAGE3_MANIFEST_BYTES,
                            "sha256": STAGE3_MANIFEST_SHA256},
        "m08_upstream_count": len(upstream),
        "m06_count": len(bindings.m06_refs_by_scope),
        "m07_count": len(bindings.m07_refs_by_scope),
        "rs05_snapshot_version": bindings.rs05_snapshot_version,
        "selection": "原件链 + M08 upstream 绑定集；禁扫库/latest/current",
    }
    return bindings, state


def load_daily_manifest_document(
    manifest_path: Path,
    *,
    expected_manifest_sha256: str | None = None,
) -> tuple[dict[str, Any], int, str]:
    """Read and validate a daily pinned manifest file without touching any DB."""
    _require(manifest_path.is_file(), f"daily manifest 不存在: {manifest_path}")
    size, sha = _sha256_file(manifest_path)
    if expected_manifest_sha256 is not None:
        _require(
            _DIGEST_RE.fullmatch(expected_manifest_sha256) is not None
            and sha == expected_manifest_sha256,
            f"daily manifest SHA-256 不符: actual={sha} expected={expected_manifest_sha256}",
        )
    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Stage4Blocked(f"daily manifest 不可解析: {exc}") from exc
    _require(
        isinstance(doc, dict) and doc.get("schema_version") == DAILY_MANIFEST_SCHEMA,
        f"daily manifest schema_version 须为 {DAILY_MANIFEST_SCHEMA}",
    )
    _require(
        doc.get("read_semantics") == REG.READ_SEMANTICS,
        f"daily manifest read_semantics 须为 {REG.READ_SEMANTICS}",
    )
    for field_name in ("trade_date", "cutoff_at", "dbname", "schema", "purpose",
                       "rs05_snapshot_version"):
        val = doc.get(field_name)
        _require(
            isinstance(val, str) and bool(val.strip()),
            f"daily manifest 缺非空字段 {field_name}",
        )
    try:
        td = date.fromisoformat(doc["trade_date"])
        cutoff = datetime.fromisoformat(doc["cutoff_at"])
    except ValueError as exc:
        raise Stage4Blocked(f"daily manifest 日期/cutoff 非法: {exc}") from exc
    _require(cutoff.tzinfo is not None and cutoff.utcoffset() is not None,
             "daily manifest cutoff_at 须 aware")
    expected_rs05 = rs05_snapshot_version_for_date(td)
    _require(
        doc["rs05_snapshot_version"] == expected_rs05,
        f"daily manifest rs05_snapshot_version={doc['rs05_snapshot_version']!r} "
        f"!= 登记值 {expected_rs05!r}",
    )
    # Verify every pinned artifact file bytes + SHA-256 if listed.
    artifacts = doc.get("artifacts")
    _require(isinstance(artifacts, dict), "daily manifest artifacts 须为 dict")
    base_dir = manifest_path.parent
    for name, entry in artifacts.items():
        _require(isinstance(entry, dict), f"daily manifest artifact {name} 非 dict")
        rel_or_abs = Path(entry.get("path", name))
        target_path = rel_or_abs if rel_or_abs.is_absolute() else (base_dir / rel_or_abs)
        _require(target_path.is_file(), f"daily manifest 引用产物不存在: {target_path}")
        actual_size, actual_sha = _sha256_file(target_path)
        _require(
            (actual_size, actual_sha) == (entry.get("bytes"), entry.get("sha256")),
            f"daily manifest 产物 {name} 字节/SHA 不符: "
            f"{(actual_size, actual_sha)} != {(entry.get('bytes'), entry.get('sha256'))}",
        )
    if "theme_fund_snapshot_artifact" in doc and doc.get("theme_fund_snapshot_artifact") is not None:
        tf_name = doc.get("theme_fund_snapshot_artifact")
        _require(
            isinstance(tf_name, str) and bool(tf_name.strip()),
            "daily manifest theme_fund_snapshot_artifact 须为非空字符串",
        )
        _require(
            tf_name in artifacts,
            f"daily manifest theme_fund_snapshot_artifact={tf_name!r} 未在 artifacts 钉版登记",
        )
        tf_scope = doc.get("theme_fund_scope")
        _require(
            tf_scope == THEME_FUND_SCOPE_ID,
            f"daily manifest theme_fund_scope={tf_scope!r} != {THEME_FUND_SCOPE_ID!r}",
        )
        tf_schema = doc.get("theme_fund_snapshot_schema_version")
        _require(
            tf_schema == THEME_FUND_SNAPSHOT_SCHEMA,
            f"daily manifest theme_fund_snapshot_schema_version={tf_schema!r} "
            f"!= {THEME_FUND_SNAPSHOT_SCHEMA!r}",
        )
        tf_universe = doc.get("theme_fund_ranking_universe")
        _require(
            tf_universe == THEME_FUND_RANKING_UNIVERSE_ID,
            f"daily manifest theme_fund_ranking_universe={tf_universe!r} "
            f"!= {THEME_FUND_RANKING_UNIVERSE_ID!r}",
        )
    return doc, size, sha


def load_daily_stage4_bindings_with_state(
    service: Any,
    *,
    context: ExecutionContext,
    manifest_path: Path,
    expected_manifest_sha256: str | None = None,
) -> tuple[Stage4Bindings, dict[str, Any]]:
    """Load Stage4Bindings from a daily pinned manifest + M08 upstream_pinned_refs."""
    _require(context.verified_caller_principal == REG.M14_M12_PRINCIPAL,
             "取版主体须为登记 M14 主体")
    doc, m_size, m_sha = load_daily_manifest_document(
        manifest_path, expected_manifest_sha256=expected_manifest_sha256
    )
    trade_date = date.fromisoformat(doc["trade_date"])
    cutoff_at = datetime.fromisoformat(doc["cutoff_at"])
    _require(
        (context.trade_date, context.cutoff_at) == (trade_date, cutoff_at),
        "daily manifest 交易日/cutoff 与执行上下文不符",
    )
    _require(
        context.purpose == doc["purpose"],
        f"daily manifest purpose={doc['purpose']!r} != context.purpose={context.purpose!r}",
    )

    def _pinned_pair(section_key: str) -> tuple[str, str]:
        sec = doc.get(section_key)
        _require(isinstance(sec, dict), f"daily manifest 缺 {section_key}")
        ref, digest = sec.get("pinned_version_ref"), sec.get("content_digest")
        _require(
            isinstance(ref, str) and bool(ref.strip())
            and isinstance(digest, str) and _DIGEST_RE.fullmatch(digest) is not None,
            f"daily manifest {section_key} ref/digest 非法",
        )
        return ref, digest

    composite_ref, composite_digest = _pinned_pair("m02_composite")
    hard_ref, hard_digest = _pinned_pair("hard_anchor")
    m05_ref_manifest, m05_digest_manifest = _pinned_pair("m05")
    m08_ref, m08_digest = _pinned_pair("m08")

    for ref, digest, kind, target in (
            (composite_ref, composite_digest, "MARKET_ENVIRONMENT_COMPOSITE", "MARKET_WIDE"),
            (hard_ref, hard_digest, "EQUITY_DAILY_ANCHOR_SNAPSHOT", REG.HARD_ANCHOR_STOCK_ID)):
        d = read_pinned_checked(
            service, context, ref, category=_CORE[0], authority=_CORE[1],
            producer="M02", kind=kind, expected_digest=digest).descriptor
        _require(d.target_scope_key == target, f"M02 target 不符: {ref}")
        _upstream_plan_none(d)

    m08 = read_pinned_checked(
        service, context, m08_ref, category=_CORE[0], authority=_CORE[1],
        producer="M08", kind="MAINLINE_ESTABLISHMENT_ADJUDICATION",
        expected_digest=m08_digest)
    _upstream_plan_none(m08.descriptor)
    upstream = tuple(m08.descriptor.upstream_pinned_refs)
    _require(bool(upstream) and len(set(upstream)) == len(upstream),
             "M08 upstream_pinned_refs 空或重复")
    by_node: dict[str, dict[str, str]] = {n: {} for n in _UPSTREAM_KINDS.values()}
    for ref in upstream:
        parts = ref.split(":", 4)
        _require(len(parts) == 5 and parts[0] == "m12"
                 and parts[1] == "CORE_AUTHORITATIVE"
                 and (parts[2], parts[3]) in _UPSTREAM_KINDS,
                 f"M08 绑定集外/研究/未知 ref，整集停: {ref}")
        node = _UPSTREAM_KINDS[(parts[2], parts[3])]
        d = read_pinned_checked(
            service, context, ref, category=_CORE[0], authority=_CORE[1],
            producer=parts[2], kind=parts[3]).descriptor
        _upstream_plan_none(d)
        _require(d.target_scope_key not in by_node[node],
                 f"{node} target 重复/多版: {d.target_scope_key}")
        by_node[node][d.target_scope_key] = ref
    _require(set(by_node["M05_FIXED_CANDIDATES"]) == {"MARKET_WIDE"},
             "M08 绑定集 M05 须恰 MARKET_WIDE 一件")
    _require(by_node["M05_FIXED_CANDIDATES"]["MARKET_WIDE"] == m05_ref_manifest,
             "M08 绑定集 M05 ref 与 daily manifest m05 ref 不符")
    read_pinned_checked(
        service, context, m05_ref_manifest, category=_CORE[0], authority=_CORE[1],
        producer="M05", kind="FIXED_CANDIDATE_SET", expected_digest=m05_digest_manifest)
    m06_f5_all_unsaved = (
        doc.get("m06_count") == 0
        and doc.get("m06_f5_reason") == "M06_M04_ALL_TRACKS_BLOCKED"
        and not by_node["M06_INDUSTRY_LOGIC"]
        and bool(by_node["M07_MARKET_RECOGNITION"])
    )
    _require(
        m06_f5_all_unsaved
        or (bool(by_node["M06_INDUSTRY_LOGIC"])
            and set(by_node["M06_INDUSTRY_LOGIC"])
            == set(by_node["M07_MARKET_RECOGNITION"])),
        "M06 正式与 M07 最终 target 集不 1-1（且非全集 F5 未保存）",
    )
    rs05_version = doc["rs05_snapshot_version"]
    bindings = Stage4Bindings(
        composite_ref, hard_ref, m08_ref, m05_ref_manifest,
        tuple(sorted(by_node["M06_INDUSTRY_LOGIC"].items())),
        tuple(sorted(by_node["M07_MARKET_RECOGNITION"].items())),
        rs05_version)
    state = {
        "daily_manifest": {"path": str(manifest_path), "bytes": m_size, "sha256": m_sha,
                           "schema_version": DAILY_MANIFEST_SCHEMA},
        "trade_date": trade_date.isoformat(),
        "dbname": doc["dbname"],
        "schema": doc["schema"],
        "purpose": doc["purpose"],
        "m08_upstream_count": len(upstream),
        "m06_count": len(bindings.m06_refs_by_scope),
        "m07_count": len(bindings.m07_refs_by_scope),
        "rs05_snapshot_version": rs05_version,
        "selection": "daily pinned manifest + M08 upstream 绑定集；禁扫库/latest/current",
    }
    return bindings, state


def reused_bindings(bindings: Stage4Bindings) -> tuple[tuple[str, str, str], ...]:
    """(node_id, target_scope_key, ref) 全核心，确定性序。"""
    return (
        ("M02_MARKET_ENVIRONMENT", "MARKET_WIDE", bindings.m02_composite_ref),
        ("M05_FIXED_CANDIDATES", "MARKET_WIDE", bindings.m05_ref),
        *(("M06_INDUSTRY_LOGIC", t, r) for t, r in bindings.m06_refs_by_scope),
        *(("M07_MARKET_RECOGNITION", t, r)
          for t, r in bindings.m07_refs_by_scope),
        ("M08_MAINLINE_ADJUDICATION", "MARKET_WIDE", bindings.m08_ref),
    )


def derive_cw_request_version(service: Any, *, bindings: Stage4Bindings,
                              trade_date: date, cutoff_at: datetime,
                              context: ExecutionContext | None = None) -> str:
    """逐 ref 真读 descriptor 只取已核 ref/digest；不核边、不留证据。"""
    ctx = context or make_context(
        REG.M14_M12_PRINCIPAL, run_id="stage4-cw-version",
        correlation_id="stage4-cw-version", trade_date=trade_date,
        cutoff_at=cutoff_at)
    _require(ctx.verified_caller_principal == REG.M14_M12_PRINCIPAL
             and (ctx.trade_date, ctx.cutoff_at) == (trade_date, cutoff_at),
             "CW 版本派生上下文须为登记 M14 主体同日同 cutoff")
    nodes = {n.node_id: n for n in REG.CORE_NODES}
    reused = []
    for node_id, target, ref in reused_bindings(bindings):
        node = nodes[node_id]
        d = read_pinned_checked(
            service, ctx, ref, category=_CORE[0], authority=_CORE[1],
            producer=node.producer_module, kind=node.artifact_kind).descriptor
        _require(d.target_scope_key == target, f"{node_id} target 不符: {ref}")
        _upstream_plan_none(d)
        reused.append((node_id, target, ref, d.content_digest))
    hard = read_pinned_checked(
        service, ctx, bindings.hard_anchor_ref, category=_CORE[0],
        authority=_CORE[1], producer="M02",
        kind="EQUITY_DAILY_ANCHOR_SNAPSHOT").descriptor
    _require(hard.target_scope_key == REG.HARD_ANCHOR_STOCK_ID,
             "硬锚 target 不符")
    _upstream_plan_none(hard)
    return derive_result_set_version(
        plan_id=REG.PLAN_ID, plan_version=REG.PLAN_VERSION,
        recipe_kind=REG.RECIPE_KIND, scope_tag=REG.SCOPE_TAG,
        trade_date=trade_date, cutoff_at=cutoff_at,
        read_semantics=REG.READ_SEMANTICS, recipe_digest=REG.RECIPE_DIGEST,
        rs05_snapshot_versions=((SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                 bindings.rs05_snapshot_version),),
        reused_refs=tuple(reused),
        restricted_disclosure_refs=((REG.HARD_ANCHOR_NODE_ID,
                                     REG.HARD_ANCHOR_STOCK_ID,
                                     bindings.hard_anchor_ref,
                                     hard.content_digest),),
        explicit_input_batches=(), filter_rationale_refs=REG.FILTER_RATIONALE_REFS,
        parent_result_set_version_ref=None)


def cw_anchors(cw_ref: str, descriptor: Any,
               payload: PostMarketReviewResultSet,
               ) -> tuple[PinnedRefDigestAnchor, ...]:
    """根 + manifest 已保存核心 + 硬锚 audit；skipped 无 ref 不造 anchor。"""
    _require(type(payload) is PostMarketReviewResultSet,
             "CW payload 非 exact PostMarketReviewResultSet")
    hard = [a for a in payload.audit_only_pinned_refs
            if a.declared_role is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY]
    _require(len(hard) == 1
             and hard[0].node_id == REG.HARD_ANCHOR_NODE_ID
             and hard[0].slot_id == REG.HARD_ANCHOR_SLOT_ID
             and hard[0].target_scope_key == REG.HARD_ANCHOR_STOCK_ID,
             "CW audit 硬锚须恰一条登记形")
    saved = [r for r in payload.result_set_manifest if r.pinned_version_ref]
    _require(all(r.upstream_content_digest for r in saved),
             "CW manifest 已保存记录缺 digest")
    return tuple(sorted(
        (PinnedRefDigestAnchor(REG.ROOT_SLOT_ID, "MARKET_WIDE", cw_ref,
                               descriptor.content_digest),
         *(PinnedRefDigestAnchor(r.slot_id, r.target_scope_key,
                                 r.pinned_version_ref,
                                 r.upstream_content_digest) for r in saved),
         PinnedRefDigestAnchor(hard[0].slot_id, hard[0].target_scope_key,
                               hard[0].pinned_version_ref,
                               hard[0].content_digest)),
        key=lambda a: (a.slot_id, a.target_scope_key, a.pinned_version_ref,
                       a.content_digest)))


def read_cw(service: Any, context: ExecutionContext, cw_ref: str) -> Any:
    return read_pinned_checked(
        service, context, cw_ref,
        category=AssetCategory.APPLICATION_WORKSHOP,
        authority=AuthorityClass.WORKSHOP_APPLICATION_STUDY, producer="M14",
        kind=REG.CW_ARTIFACT_KIND, plan=(REG.PLAN_ID, REG.PLAN_VERSION))


def derive_wr_request_version(service: Any, *, cw_ref: str,
                              trade_date: date, cutoff_at: datetime,
                              context: ExecutionContext | None = None) -> str:
    """M13 主体真读 CW 后由根/核心/硬锚 anchors 派生；不信任调用方。"""
    ctx = context or make_context(
        REG.M13_M12_PRINCIPAL, run_id="stage4-wr-version",
        correlation_id="stage4-wr-version", trade_date=trade_date,
        cutoff_at=cutoff_at)
    _require(ctx.verified_caller_principal == REG.M13_M12_PRINCIPAL
             and (ctx.trade_date, ctx.cutoff_at) == (trade_date, cutoff_at),
             "WR 版本派生上下文须为登记 M13 主体同日同 cutoff")
    root = read_cw(service, ctx, cw_ref)
    return derive_report_version(
        ap_r26_ref=cw_ref, ap_r26_digest=root.descriptor.content_digest,
        template_id=REG.TEMPLATE_ID, template_version=REG.TEMPLATE_VERSION,
        schema_version=REG.TEMPLATE_SCHEMA_VERSION,
        template_digest=REG.TEMPLATE_DIGEST, policy_version=REG.POLICY_VERSION,
        audience_view=AudienceView.INTERNAL_PREVIEW, trade_date=trade_date,
        cutoff_at=cutoff_at,
        anchors=cw_anchors(cw_ref, root.descriptor, root.payload_view))


# ---------------------------------------------------------------- 逐字段回读

_MAPPING_DRIFT_FIELDS = frozenset({"recipe_parameters", "structured_payload"})


def assert_payload_roundtrip(expected: Any, actual: Any, *,
                             path: str = "$") -> None:
    """逐字段 exact 核；唯一漂移 MappingProxy→dict（登记两 Mapping 面）。"""
    _roundtrip(expected, actual, path, drift=False)


def _fail(path: str, message: str) -> None:
    raise AssertionError(f"回读不符 {path}: {message}")


def _roundtrip(expected: Any, actual: Any, path: str, *, drift: bool) -> None:
    if expected is None or actual is None:
        if expected is not actual:
            _fail(path, f"None 形 {expected!r} != {actual!r}")
        return
    if drift and type(expected) is MappingProxyType and type(actual) is dict:
        pass  # 唯一允许漂移；键/值/嵌套类型下面仍逐项核
    elif type(expected) is not type(actual):
        _fail(path, f"exact 类型 {type(expected).__name__} != "
                    f"{type(actual).__name__}")
    if isinstance(expected, bool) or type(expected) in (int, str):
        if expected != actual:
            _fail(path, f"{expected!r} != {actual!r}")
    elif isinstance(expected, Enum):
        if expected is not actual:
            _fail(path, f"enum {expected!r} != {actual!r}")
    elif type(expected) is Decimal:
        if str(expected) != str(actual) \
                or expected.as_tuple() != actual.as_tuple():
            _fail(path, f"Decimal 原值/标度 {expected!s} != {actual!s}")
    elif type(expected) is datetime:
        if expected.tzinfo is None or actual.tzinfo is None \
                or expected.utcoffset() is None or actual.utcoffset() is None:
            _fail(path, "datetime 须 aware")
        a = expected.astimezone(timezone.utc)
        b = actual.astimezone(timezone.utc)
        if a != b or a.microsecond != b.microsecond:
            _fail(path, f"datetime 瞬间/微秒 {a.isoformat()} != {b.isoformat()}")
    elif type(expected) is date:
        if expected != actual:
            _fail(path, f"date {expected} != {actual}")
    elif type(expected) is bytes:
        if expected != actual:
            _fail(path, f"bytes 长度/内容 {len(expected)} != {len(actual)}")
    elif is_dataclass(expected):
        for f in fields(expected):
            _roundtrip(getattr(expected, f.name), getattr(actual, f.name),
                       f"{path}.{f.name}",
                       drift=f.name in _MAPPING_DRIFT_FIELDS)
    elif isinstance(expected, Mapping):
        if set(expected) != set(actual) \
                or any(type(k) is not type(k2) for k, k2 in
                       zip(sorted(expected, key=repr),
                           sorted(actual, key=repr))):
            _fail(path, f"Mapping 键集 {sorted(map(repr, expected))} != "
                        f"{sorted(map(repr, actual))}")
        for key in expected:
            _roundtrip(expected[key], actual[key], f"{path}[{key!r}]",
                       drift=drift)
    elif type(expected) in (tuple, list):
        if len(expected) != len(actual):
            _fail(path, f"长度 {len(expected)} != {len(actual)}")
        for i, (a, b) in enumerate(zip(expected, actual)):
            _roundtrip(a, b, f"{path}[{i}]", drift=drift)
    elif type(expected) in (set, frozenset):
        if expected != actual:
            _fail(path, f"集合 {expected!r} != {actual!r}")
    elif expected != actual:
        _fail(path, f"{expected!r} != {actual!r}")


def _descriptor_require(d: Any, expected: Mapping[str, Any], what: str) -> None:
    for name, value in expected.items():
        _require(getattr(d, name) == value,
                 f"{what} descriptor.{name}={getattr(d, name)!r} != {value!r}")
    _require(d.persisted_at is not None and d.persisted_at.tzinfo is not None,
             f"{what} persisted_at 须 aware")


def readback_cw(service: Any, context: ExecutionContext, cw_ref: str, *,
                expected_payload: PostMarketReviewResultSet) -> Any:
    """M14 主体读 CW：descriptor 全字段期望 + payload 逐字段回读。"""
    result = read_cw(service, context, cw_ref)
    p, d = expected_payload, result.descriptor
    _descriptor_require(d, {
        "asset_category": AssetCategory.APPLICATION_WORKSHOP,
        "authority_class": AuthorityClass.WORKSHOP_APPLICATION_STUDY,
        "producer_module": "M14", "artifact_kind": REG.CW_ARTIFACT_KIND,
        "natural_version_key": p.result_set_version,
        "pinned_version_ref": cw_ref, "subject_ref": REG.CW_SUBJECT_REF,
        "target_scope_key": REG.CW_TARGET_SCOPE_KEY,
        "trade_date": p.trade_date, "read_semantics": REG.READ_SEMANTICS,
        "contract_version": REG.CW_CONTRACT_VERSION,
        "rule_version": REG.CW_RULE_VERSION,
        "digest_schema_version": REG.CW_DIGEST_SCHEMA_VERSION,
        "content_digest": p.content_digest,
        "artifact_status": p.assembly_status,
        "digest_publish_eligibility": p.digest_publish_eligibility,
        "scope_version": None, "parent_version_ref": None,
        "plan_id": REG.PLAN_ID, "plan_version": REG.PLAN_VERSION,
        "scope_tag": REG.SCOPE_TAG.value}, "CW")
    _require(d.cutoff_at == p.cutoff_at, "CW descriptor cutoff 瞬间不符")
    assert_payload_roundtrip(p, result.payload_view, path="$.cw")
    return result


def readback_wr(service: Any, context: ExecutionContext, wr_ref: str, *,
                response: Any, cw_ref: str, cw_digest: str) -> Any:
    """M13 主体读 WR 并逐面核。

    M13 响应不暴露保存前 ``ReportDraftSavePayload``（接口事实），故
    回读面为：descriptor 全字段期望、payload 内容摘要现场重算、双
    model digest 重算、HTML bytes 与响应 rendered artifact exact、
    record 逐字段、anchors/自然键重算、第二读逐字段全等。完整 DTO
    codec 往返由临时真库探针另证，不在此冒充保存前对象比对。
    """
    from engines.support_engine.m13_report import (
        compute_content_digest, compute_full_model_digest, compute_pm_digest,
    )
    from engines.support_engine.stage4_identity import report_version_from_payload

    def read() -> Any:
        return read_pinned_checked(
            service, context, wr_ref, category=AssetCategory.REPORT,
            authority=AuthorityClass.REPORT_DOCUMENT, producer="M13",
            kind=REG.WR_ARTIFACT_KIND)

    result, again = read(), read()
    p, d, record = result.payload_view, result.descriptor, \
        response.report_version_record
    _require(record is not None and response.rendered_artifact is not None,
             "WR 响应缺 record/rendered")
    assert_payload_roundtrip(p, again.payload_view, path="$.wr")
    _descriptor_require(d, {
        "asset_category": AssetCategory.REPORT,
        "authority_class": AuthorityClass.REPORT_DOCUMENT,
        "producer_module": "M13", "artifact_kind": REG.WR_ARTIFACT_KIND,
        "pinned_version_ref": wr_ref, "subject_ref": "MARKET_WIDE",
        "target_scope_key": "MARKET_WIDE", "trade_date": p.trade_date,
        "read_semantics": REG.READ_SEMANTICS,
        "contract_version": REG.WR_CONTRACT_VERSION,
        "rule_version": REG.WR_RULE_VERSION,
        "digest_schema_version": REG.WR_DIGEST_SCHEMA_VERSION,
        "content_digest": p.report_content_digest,
        "scope_version": None, "parent_version_ref": None,
        "plan_id": None, "plan_version": None, "scope_tag": None}, "WR")
    _require(d.natural_version_key == ":".join((
        p.wr_record_namespace.value, p.report_type.value,
        p.audience_view.value, p.trade_date.isoformat(), p.report_version)),
        "WR 自然键不符")
    _require(compute_content_digest(p) == p.report_content_digest
             and compute_pm_digest(p.projected_document_model)
             == p.projected_document_model_digest
             and compute_full_model_digest(p.projected_document_model)
             == p.full_document_model_digest
             and hashlib.sha256(p.final_html_bytes).hexdigest()
             == p.html_integrity_hash, "WR digest/HTML hash 重算不符")
    _require(p.ap_r26_execution_ref == cw_ref
             and report_version_from_payload(
                 p, template_digest=REG.TEMPLATE_DIGEST,
                 policy_version=REG.POLICY_VERSION,
                 ap_r26_digest=cw_digest) == p.report_version,
             "WR 根引用/版本重算不符")
    assert_payload_roundtrip(response.rendered_artifact.html_bytes,
                             p.final_html_bytes, path="$.wr.final_html_bytes")
    for name in ("wr_record_namespace", "report_type", "audience_view",
                 "trade_date", "read_semantics", "report_version",
                 "parent_report_version_ref", "report_gate_status",
                 "approval_state", "publish_state", "report_content_digest",
                 "projected_document_model_digest", "full_document_model_digest",
                 "asset_delivery_mode", "embedded_chart_manifest",
                 "html_integrity_hash", "template_id", "template_version",
                 "schema_version", "ap_r26_execution_ref",
                 "referenced_pinned_versions",
                 "referenced_pinned_version_digests", "t1_disclosure_codes",
                 "t2_disclosure_codes", "t3_suppression_manifest",
                 "generation_mode", "generator_model_id", "prompt_version"):
        assert_payload_roundtrip(getattr(record, name), getattr(p, name),
                                 path=f"$.wr.{name}")
    _require(record.report_pinned_version_ref == wr_ref
             and record.wr_save_status is SaveStatus.SAVED
             and record.cutoff_at == p.cutoff_at
             and record.persisted_at == d.persisted_at, "WR record 面不符")
    return result


# ---------------------------------------------------------- 副作用/双跑/三处

def side_effect_snapshot(
    repository: Any,
    *,
    formal_connect_params: Mapping[str, Any] | None = None,
    pgpassfile: str | None = None,
    include_formal_db: bool = True,
) -> dict[str, Any]:
    """只读行数+预算+正式库不变量快照；public/cmd_core 只 SELECT，绝不写。"""
    counts = repository.acceptance_row_counts()
    budget = repository.check_budget()
    snap: dict[str, Any] = {
        "row_counts": counts,
        "budget": {f.name: getattr(budget, f.name)
                   for f in fields(budget)} if is_dataclass(budget)
        else str(budget),
    }
    if hasattr(repository, "list_assets"):
        snap["wr_asset_count"] = read_wr_asset_count(repository)
    if include_formal_db:
        from runtime.e2e_stage1 import M12_CONNECT_PARAMS
        from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE
        snap["formal_db"] = read_formal_db_state(
            connect_params=formal_connect_params or M12_CONNECT_PARAMS,
            pgpassfile=pgpassfile if pgpassfile is not None else DEFAULT_PGPASSFILE,
        )
    return snap


def check_side_effects(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    *,
    schema: str,
    expected_new_assets: int,
    forbid_wr_writes: bool = False,
    baseline: FormalDbBaseline = FORMAL_DB_BASELINE_20261228,
) -> dict[str, Any]:
    """核验正式库基线(47表/94 policies/17 login roles/6 seed snapshots)与零真副作用。

    检查失败抛出 ``SideEffectCheckFailed``，明确区分 ``BASELINE_STALE``（口径过期）
    与 ``REAL_SIDE_EFFECT``（真副作用）。
    """
    verdict = evaluate_side_effects(
        before, after, schema=schema, expected_new_assets=expected_new_assets,
        forbid_wr_writes=forbid_wr_writes, baseline=baseline,
    )
    if verdict.kind is not SideEffectFailureKind.OK:
        parts = [f"side_effect_check={verdict.kind.value} (baseline={verdict.baseline_tag})"]
        if verdict.stale_diffs:
            parts.append("口径过期(BASELINE_STALE): " + "; ".join(verdict.stale_diffs))
        if verdict.side_effect_diffs:
            parts.append("真副作用(REAL_SIDE_EFFECT): " + "; ".join(verdict.side_effect_diffs))
        raise SideEffectCheckFailed(
            " | ".join(parts),
            failure_kind=verdict.kind,
            stale_diffs=verdict.stale_diffs,
            side_effect_diffs=verdict.side_effect_diffs,
            baseline_tag=verdict.baseline_tag,
        )
    a, b = before["row_counts"][schema], after["row_counts"][schema]
    return {
        "status": verdict.kind.value,
        "baseline_tag": verdict.baseline_tag,
        "asset_delta": verdict.asset_delta,
        "audit_delta": verdict.audit_delta,
        "wr_asset_delta": verdict.wr_asset_delta,
        "public": after["row_counts"]["public"],
        "formal_db": verdict.formal_after,
        "assets_before": a["m12_assets"],
        "assets_after": b["m12_assets"],
    }


def check_double_run(first: Mapping[str, Any],
                     second: Mapping[str, Any]) -> dict[str, Any]:
    """同输入双跑：ref/version/digest 全等，第二跑零新资产且复用回执。"""
    keys = ("cw_ref", "cw_version", "cw_digest", "wr_ref", "wr_version",
            "wr_digest")
    _require(all(first.get(k) == second.get(k) and first.get(k) for k in keys),
             "双跑 ref/version/digest 不全等")
    _require(second.get("asset_delta") == 0, "第二跑资产增量须 0")
    _require(second.get("cw_idempotent_reused") is True
             and second.get("wr_idempotent_reused") is True,
             "第二跑 CW/WR 回执须 idempotent_reused")
    return {"idempotent": True, **{k: first[k] for k in keys}}


def _section(payload: Any, slot_id: str) -> Mapping[str, Any]:
    blocks = [b for b in payload.projected_document_model.sections
              if b.slot_id == slot_id]
    _require(len(blocks) == 1, f"WR 区块 {slot_id} 须恰一")
    return blocks[0].structured_payload


def three_place_consistency(*, m02: Any, hard: Any, m05: Any, cw: Any,
                            wr_payload: Any) -> dict[str, Any]:
    """§11.1 三处一致：M12 落库资产 + CW 引用 + WR structured_payload。

    ``m02/hard/m05/cw`` 均为 pinned 读结果；不另写 SQL、不作数值
    近似，Decimal 比原值字符串全等。RS-05 只核 CW 投影与 WR 区块
    （envelope 真读双核在 M13 引擎内），热点/目录/818/95 以 M05
    绑定资产复算。样本期望值不进本函数判据，验收报告另绑实测。
    """
    rs, out = cw.payload_view, {}
    manifest = {(r.node_id, r.target_scope_key): r
                for r in rs.result_set_manifest if r.pinned_version_ref}
    hard_entry = [a for a in rs.audit_only_pinned_refs
                  if a.node_id == REG.HARD_ANCHOR_NODE_ID]
    _require(len(hard_entry) == 1, "CW 硬锚 audit 须恰一")
    for label, read, node in (("m02", m02, "M02_MARKET_ENVIRONMENT"),
                              ("m05", m05, "M05_FIXED_CANDIDATES")):
        r = manifest.get((node, "MARKET_WIDE"))
        _require(r is not None
                 and (r.pinned_version_ref, r.upstream_content_digest)
                 == (read.descriptor.pinned_version_ref,
                     read.descriptor.content_digest), f"CW {label} 引用不符")
    _require((hard_entry[0].pinned_version_ref, hard_entry[0].content_digest)
             == (hard.descriptor.pinned_version_ref,
                 hard.descriptor.content_digest), "CW 硬锚 audit ref/digest 不符")

    anchor = _section(wr_payload, REG.HARD_ANCHOR_SLOT_ID)
    ohlc = {k: str(getattr(hard.payload_view, k))
            for k in ("open", "high", "low", "close")}
    _require(all(anchor.get(k) == v for k, v in ohlc.items())
             and anchor.get("pinned_version_ref")
             == hard.descriptor.pinned_version_ref
             and anchor.get("content_digest") == hard.descriptor.content_digest
             and list(anchor.get("limitations") or ())
             == list(hard.descriptor.limitations_and_open_disclosures),
             "硬锚三处（资产/CW audit/WR 字符串）不全等")
    out["hard_anchor"] = {"ref": hard.descriptor.pinned_version_ref,
                          "digest": hard.descriptor.content_digest, **ohlc}

    p, block = m02.payload_view, _section(wr_payload, "M02_MARKET_ENVIRONMENT")
    sse = [f for f in p.e01.f01_fields
           if f.index_id == "1:000001" and f.field_name == "close"]
    _require(len(sse) == 1 and sse[0].value is not None, "M02 SSE close 须恰一")
    wr_sse = [f for f in block["e01"]["fields"]
              if f["index_id"] == "1:000001" and f["field_name"] == "close"]
    breadth = {k: getattr(p.e02, k) for k in (
        "advance_count", "decline_count", "flat_count", "known_count",
        "unknown_count", "total_count")}
    _require(len(wr_sse) == 1 and wr_sse[0]["value"] == str(sse[0].value)
             and all(block["e02"][k] == v for k, v in breadth.items())
             and breadth["advance_count"] + breadth["decline_count"]
             + breadth["flat_count"] == breadth["known_count"]
             and block["e05"]["big_loss_count"] == p.e05.big_loss_count
             and block["e05"]["big_loss_threshold_pct"]
             == str(p.e05.big_loss_threshold_pct),
             "M02 SSE/广度/大跌三处不全等")
    out["m02"] = {"sse_close": str(sse[0].value), **breadth,
                  "big_loss_count": p.e05.big_loss_count,
                  "big_loss_threshold_pct": str(p.e05.big_loss_threshold_pct)}

    q, block = m05.payload_view, _section(wr_payload, "M05_FIXED_CANDIDATES")
    mapped = sum(len(c.aggregation_evidence.raw_hotspot_refs)
                 for c in q.candidates)
    values = {"candidate_count": len(q.candidates),
              "mapped_raw_hotspot_ref_count": mapped,
              "unmapped_hotspot_count": len(q.unmapped_hotspots),
              "hotspot_total_derived": mapped + len(q.unmapped_hotspots)}
    _require(all(block[k] == v for k, v in values.items())
             and block["directory"]["catalog"]["row_count"]
             == q.directory_view.catalog.row_count
             and block["directory"]["taxonomy"]["row_count"]
             == q.directory_view.taxonomy.row_count,
             "M05 热点/目录三处不全等")
    out["m05"] = {**values,
                  "catalog_row_count": q.directory_view.catalog.row_count,
                  "taxonomy_row_count": q.directory_view.taxonomy.row_count}

    proj = rs.formal_history_anchors.full_market_live_anchor
    block = _section(wr_payload, REG.RS05_SLOT_ID)
    expected_rs05 = rs05_snapshot_version_for_date(rs.trade_date)
    _require(block["snapshot_version"] == proj.echoed_snapshot_version
             == expected_rs05
             and block["live_count"] == len(proj.verified_live_mainline_ids)
             and block["record_count"]
             == block["live_count"] + block["non_live_count"],
             "RS-05 CW 投影/WR 区块不全等")
    out["rs05"] = {"snapshot_version": block["snapshot_version"],
                   "record_count": block["record_count"],
                   "live_count": block["live_count"]}
    return out
