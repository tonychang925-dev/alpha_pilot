"""AlphaPilot 对象全集纯逻辑与 M05 封闭完整性谓词（阶段4包 B）。

本模块承接原 ``m14_assembly.py:769-1068`` 的 §2.4.1 路径解析、截断
扫描、规范类型白名单、证明结构、六项绑定与全集准入纯逻辑（逐字迁移，
含 H1 白名单与 DEV-M14-01 通道 B 恒拒的 ``admit_subject_universe``；
小助手 ``is_blank``/``is_implicit_ref``/``is_aware``/``is_sha256`` 同源
迁移），并在其上落阶段4唯一 M05 封闭谓词
``AP-M05-CANDIDATE-UNIVERSE-COMPLETE`` v0.1（Mira 批复 #15
7685895145 B4-08、接口规格 §3.3）。M12 attestation 与 M14 必须 import
同一 ``evaluate_m05_candidate_universe`` 函数对象；本模块不 import
M12/M14 引擎、runtime 登记或 repository，无环、零 SQL、零 I/O。

全集口径（B4-08）：U 是 ``$.candidates[]`` 的全部展开，不静默缩全集；
``ELIGIBLE_FOR_EVALUATION`` 与 ``SKIPPED_LIVE_EXISTING`` 两分区不交且
并集等于 U。样本计数不进代码判据，本模块不硬编码任何样本基数。

签名边界（实码核对后明示，不冒充）：冻结 ``AssetDescriptor``
（core/contracts/m12.py）无 node_id 字段，规格 §3.3 签名亦无 recipe
节点、requested ref 或 expected digest。故六项绑定在本纯层核为：
声明 node_id 精确等于登记节点字面、producer/kind/target 三方全等、
pinned ref 非隐式且精确等于 M12 分配形
``m12:{category}:{producer}:{kind}:{natural}``（各段 quote，见
m12_collaboration.allocate_pinned_version_ref；因无环约束不在此 import
M12 引擎）、digest 为 descriptor=payload=``M05-DIGEST-v2`` 现场重算。
「source 与登记共用 source 全等、descriptor ref/digest 与调用方
requested/expected 全等、读 COMPLETE 且 SAVED」由调用方（M12 签发法
与 M14 reused 绑定，规格 §3.3/包 B）在调用前后核，本纯函数不自报、
不替代。谓词 digest 在本层只核 64 位小写 SHA-256 形与证明结构，其与
登记表规范文本摘要的全等同归调用方的登记 source 全等核。

失败一律回 ``None``（fail-closed）：不抛业务异常、不造占位、不降级为
子集、不静默去重。零 fallback/mock/默认值填充。
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, fields as _dc_fields, is_dataclass
from datetime import date, datetime, time, timezone
from decimal import Decimal
from enum import Enum
from types import FunctionType, MappingProxyType, MemberDescriptorType
from typing import Any
from urllib.parse import quote
from uuid import UUID
from zoneinfo import ZoneInfo

from core.contracts.m05 import (
    CONTRACT_VERSION_M05, DIGEST_SCHEMA_VERSION as M05_DIGEST_SCHEMA_VERSION,
    M05_ARTIFACT_KIND, M05_PRODUCER_MODULE, ArtifactStatus, CandidateCluster,
    DownstreamDispatchEligibility, FixedCandidateSet, IdentityClassification,
    PublishEligibility,
)
from core.contracts.m12 import (
    AssetCategory, AssetDescriptor, AuthorityClass, SnapshotDomain,
    WritePortKind,
)
from core.contracts.m14 import (
    FORBIDDEN_IMPLICIT_VERSION_TOKENS, LIVE_MAINLINES_ALL_SENTINEL_SCOPE_KEY,
    MARKET_WIDE_SCOPE_KEY, SUBJECTS_ALL_SENTINEL_SCOPE_KEY,
    ApprovedRecipeNodeSpec, SubjectUniverseCompletenessProofKind,
    SubjectUniverseFieldCompletenessSpec, SubjectUniverseSourceKind,
    SubjectUniverseSourceSpec,
)
from engines.theme_engine.m05_hotspot_discovery import (
    compute_content_digest as _compute_m05_content_digest,
)

AS = ArtifactStatus

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_FIELD_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def is_blank(v: Any) -> bool:
    return not isinstance(v, str) or not v.strip()


def is_implicit_ref(v: Any) -> bool:
    return is_blank(v) or v.strip().lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS \
        or v.strip().upper().startswith("TMP")


def is_aware(v: Any) -> bool:
    return isinstance(v, datetime) and v.tzinfo is not None and v.utcoffset() is not None


def is_sha256(v: Any) -> bool:
    return isinstance(v, str) and bool(_SHA256.match(v))


# ================= §2.4.1 路径 / 对象全集准入 =================
# 以下至 admit_subject_universe 逐字迁移自 m14_assembly.py:769-1068，
# 仅节标题行由本模块承接；M14 接线时删除第二份并 import 本模块同名对象。

def parse_subject_path(path: Any) -> tuple[str, ...] | None:
    """EBNF：$ segment+，至少一个 []；回段序列（[] 字面）或 None。"""
    if not isinstance(path, str) or not path.startswith("$") or len(path) < 3:
        return None
    rest, segs = path[1:], []
    while rest:
        if rest.startswith("[]"):
            segs.append("[]"); rest = rest[2:]
        elif rest.startswith("."):
            m = re.match(r"\.([A-Za-z_][A-Za-z0-9_]*)", rest)
            if not m:
                return None
            segs.append(m.group(1)); rest = rest[m.end():]
        else:
            return None
    return tuple(segs) if "[]" in segs else None


def parse_attestation_path(path: Any) -> tuple[str, ...] | None:
    if not isinstance(path, str) or not path.startswith("$."):
        return None
    parts = path[2:].split(".")
    return tuple(parts) if parts and all(_FIELD_KEY.match(p) for p in parts) else None


_SIGNAL_NAMES = frozenset({"truncated", "has_more", "is_subset",
                           "next_page_token", "total_count"})
_MAPPING_TYPES = frozenset({dict, OrderedDict, MappingProxyType})
_SCALAR_TYPES = frozenset({type(None), bool, int, float, str, bytes, Decimal,
                           date, datetime, time, UUID})
_NT_INTERNALS = frozenset({"_fields", "_field_defaults", "_make", "_replace",
                           "_asdict"})


def _dto_class_clean(cls: type, field_names: frozenset) -> bool:
    """冻结 DTO 类面：信号属性/字段外数据属性（含 ClassVar/额外 slot）/
    动态属性钩子一律不洁；只许字段、dunder、NamedTuple 内部与方法。"""
    for klass in cls.__mro__:
        if klass in (object, tuple):
            continue
        for name, attr in vars(klass).items():
            if name in ("__getattr__", "__getattribute__"):
                return False
            if name in field_names or name in _NT_INTERNALS \
                    or (name.startswith("__") and name.endswith("__")):
                continue
            if name in _SIGNAL_NAMES:
                return False
            if type(attr) not in (FunctionType, classmethod, staticmethod,
                                  property):
                return False
    return True


def _instance_dict(node: Any) -> dict | None:
    try:
        d = object.__getattribute__(node, "__dict__")
    except AttributeError:
        return None
    return d if type(d) is dict else {"\x00": 1}   # 非 dict 即不洁


def _dto_fields(node: Any) -> dict[str, Any] | None:
    """干净冻结具名 DTO 字段表（frozen dataclass 或 NamedTuple），其余 None：
    字段外实例附加属性、类级信号/数据属性、缺字段均不认（H1 白名单）。"""
    if is_dataclass(node) and not isinstance(node, type) \
            and node.__dataclass_params__.frozen:
        names = tuple(f.name for f in _dc_fields(node))
        d = _instance_dict(node) or {}
        if len(set(names)) != len(names) or not set(d) <= set(names) \
                or not _dto_class_clean(type(node), frozenset(names)):
            return None
        out = {}
        for name in names:   # 只读实例 dict/slot 本身，不取类默认值冒充
            if name in d:
                out[name] = d[name]
                continue
            slot = next((vars(k)[name] for k in type(node).__mro__
                         if type(vars(k).get(name)) is MemberDescriptorType), None)
            if slot is None:
                return None
            try:
                out[name] = slot.__get__(node)
            except AttributeError:
                return None
        return out
    if isinstance(node, tuple) and type(node) is not tuple:
        names = vars(type(node)).get("_fields") or next(
            (vars(k)["_fields"] for k in type(node).__mro__[1:]
             if "_fields" in vars(k)), None)
        if type(names) is tuple and len(names) == len(node) \
                and all(type(n) is str for n in names) \
                and len(set(names)) == len(names) \
                and not (_instance_dict(node) or {}) \
                and _dto_class_clean(type(node), frozenset(names)):
            return dict(zip(names, node))
    return None


def _field(node: Any, key: str) -> tuple[bool, Any]:
    if type(node) in _MAPPING_TYPES:
        return (key in node, node.get(key))
    try:
        dto = _dto_fields(node)
    except Exception:
        return (False, None)   # 畸形 DTO 面无法证明，拒识
    return (key in dto, dto.get(key)) if dto is not None else (False, None)


def _named_violation(f: dict, seen: frozenset, depth: int) -> bool:
    """具名层五类信号 exact 规则（F1 不变）+ 值递归白名单。"""
    if any(k in f and f[k] is not False
           for k in ("truncated", "has_more", "is_subset")):
        return True
    if "next_page_token" in f and f["next_page_token"] is not None:
        return True
    if "total_count" in f:
        total = f["total_count"]
        arrays = [v for k, v in f.items() if k != "total_count"
                  and type(v) in (list, tuple)]
        if type(total) is not int or len(arrays) != 1 or len(arrays[0]) != total:
            return True
    return any(_scan(v, seen, depth + 1) for v in f.values())


def _scan(node: Any, seen: frozenset, depth: int) -> bool:
    if depth > 100 or id(node) in seen:   # 过深/循环无法证明完整，拒识
        return True
    t = type(node)
    if t in _SCALAR_TYPES:   # exact 标量；子类（含附加属性）不在白名单
        return t in (datetime, time) and node.tzinfo is not None \
            and type(node.tzinfo) not in (timezone, ZoneInfo)
    seen = seen | {id(node)}
    if isinstance(node, Enum):
        d = _instance_dict(node) or {}
        return d.get("_name_") in _SIGNAL_NAMES or "_value_" not in d \
            or not set(d) <= {"_value_", "_name_", "__objclass__", "_sort_order_"} \
            or any(n in _SIGNAL_NAMES for k in t.__mro__ for n in vars(k)) \
            or _scan(d["_value_"], seen, depth + 1)
    if t in _MAPPING_TYPES:   # exact dict/OrderedDict/MappingProxyType
        if _instance_dict(node) or any(type(k) is not str for k in node):
            return True   # 附加属性/非 str 键（含信号 tuple 键）
        return _named_violation(dict(node), seen, depth)
    if t in (list, tuple):   # exact；信号名二元组不论载体一律拒识
        if len(node) == 2 and type(node[0]) is str and node[0] in _SIGNAL_NAMES:
            return True
        return any(_scan(v, seen, depth + 1) for v in node)
    if t is frozenset:   # 元素递归核验；set 不在白名单
        return any(_scan(v, seen, depth + 1) for v in node)
    dto = _dto_fields(node)
    if dto is not None:
        return _named_violation(dto, seen, depth)
    return True   # 未知结构（set/非冻结/自定义/未知容器/子类）即拒


def _truncation_signal(node: Any) -> bool:
    """§2.4.1(1)(3) 载荷完整性（F1+H1）：规范类型白名单递归扫描，
    截断/子集/分页未尽信号或完整性无法证明（未知结构/循环/异常）
    一律 True=fail-closed，不只补字面反例。"""
    try:
        return _scan(node, frozenset(), 0)
    except Exception:   # 扫描本身异常=无法证明完整，拒识不放行
        return True

def extract_subject_ids(payload: Any, path: str) -> tuple[str, ...] | None:
    """确定性解析全量 fail-closed：缺失/null/类型错/重复/截断恒 None。"""
    segs = parse_subject_path(path)
    if segs is None or payload is None or _truncation_signal(payload):
        return None
    nodes = [payload]
    for seg in segs:
        nxt = []
        for n in nodes:
            if seg == "[]":
                if type(n) not in (list, tuple):
                    return None
                nxt.extend(n)
            else:
                ok, v = _field(n, seg)
                if not ok or v is None:
                    return None
                nxt.append(v)
        nodes = nxt
    reserved = {SUBJECTS_ALL_SENTINEL_SCOPE_KEY, LIVE_MAINLINES_ALL_SENTINEL_SCOPE_KEY,
                MARKET_WIDE_SCOPE_KEY} | set(FORBIDDEN_IMPLICIT_VERSION_TOKENS)
    out = []
    for v in nodes:
        if type(v) is not str or not v.strip() or v in reserved \
                or any(ord(c) < 0x20 or ord(c) == 0x7F for c in v) \
                or v != unicodedata.normalize("NFC", v.strip()):
            return None
        out.append(v)
    if len(set(out)) != len(out):   # 重复规范化 ID 严禁静默去重
        return None
    present, legal = _field(payload, "is_verified_legal_empty")
    if present and (type(legal) is not bool or legal != (len(out) == 0)):
        return None   # 顶层合法空集标志须 exact bool 且双向一致（F1）
    return tuple(sorted(out))


def proof_structure_ok(spec: SubjectUniverseSourceSpec) -> bool:
    p = spec.field_completeness_proof
    if p is None:
        return True
    if p.proof_kind is SubjectUniverseCompletenessProofKind.FIELD_COMPLETENESS_ATTESTATION:
        return parse_attestation_path(p.attestation_field_path) is not None \
            and (p.attestation_expected_value is True
                 or (isinstance(p.attestation_expected_value, str)
                     and bool(p.attestation_expected_value.strip()))) \
            and p.attestation_target_path_binding == spec.subject_id_field_path \
            and p.predicate_id is None and p.predicate_version is None \
            and p.predicate_digest is None
    return not is_implicit_ref(p.predicate_id) \
        and not is_implicit_ref(p.predicate_version) \
        and is_sha256(p.predicate_digest) \
        and p.attestation_field_path is None \
        and p.attestation_expected_value is None \
        and p.attestation_target_path_binding is None


@dataclass(frozen=True)
class SubjectUniverseSourceFacts:
    """运行期实际源产物事实（六项绑定+载荷；RS-05 用 anchor 字段）。"""
    artifact_status: ArtifactStatus | None = None
    payload: Any = None
    node_id: str | None = None
    producer_module: str | None = None
    artifact_kind: str | None = None
    target_scope_key: str | None = None
    pinned_version_ref: str | None = None
    content_digest: str | None = None
    expected_pinned_version_ref: str | None = None
    expected_content_digest: str | None = None
    forward_consumable: bool = False
    snapshot_domain: SnapshotDomain | None = None
    echoed_snapshot_version: str | None = None
    requested_snapshot_version: str | None = None
    version_and_date_binding_verified: bool = False
    anchor_verdict: str | None = None   # ANCHOR_COMPLETE/UNKNOWN/BLOCKED/FAILED


@dataclass(frozen=True)
class SubjectUniverseOutcome:
    branch: str          # NONEMPTY / EMPTY / FAILED / BLOCKED / UNKNOWN
    universe: tuple[str, ...] = ()
    nc2_violation: bool = False


def _six_binding_ok(spec: SubjectUniverseSourceSpec, f: SubjectUniverseSourceFacts,
                    source_node: ApprovedRecipeNodeSpec | None) -> bool:
    return f.node_id == spec.source_node_id \
        and f.producer_module == spec.source_producer_module \
        and (source_node is None or f.producer_module == source_node.producer_module) \
        and f.artifact_kind == spec.source_artifact_kind \
        and (source_node is None or f.artifact_kind == source_node.artifact_kind) \
        and f.target_scope_key == spec.source_target_scope_key \
        and not is_implicit_ref(f.pinned_version_ref) \
        and f.pinned_version_ref == f.expected_pinned_version_ref \
        and is_sha256(f.content_digest) \
        and f.content_digest == f.expected_content_digest


def admit_subject_universe(spec: SubjectUniverseSourceSpec,
                           facts: SubjectUniverseSourceFacts,
                           source_node: ApprovedRecipeNodeSpec | None = None
                           ) -> SubjectUniverseOutcome:
    """§2.4.1(1)-(4) + DEV-M14-01：通道 B 两证明恒拒，校验保留。"""
    blocked = SubjectUniverseOutcome("BLOCKED", (), True)
    if spec.source_kind is SubjectUniverseSourceKind.IMPLICATED_RS05_SNAPSHOT:
        if facts.anchor_verdict == "ANCHOR_FAILED":
            return SubjectUniverseOutcome("FAILED")
        if facts.anchor_verdict == "ANCHOR_UNKNOWN":
            return SubjectUniverseOutcome("UNKNOWN")
        if facts.anchor_verdict != "ANCHOR_COMPLETE" \
                or facts.snapshot_domain is not spec.source_rs05_domain \
                or facts.artifact_kind != spec.source_artifact_kind \
                or facts.echoed_snapshot_version != facts.requested_snapshot_version \
                or is_implicit_ref(facts.requested_snapshot_version) \
                or facts.version_and_date_binding_verified is not True \
                or facts.artifact_status is not AS.COMPLETE:
            return blocked
        ids = extract_subject_ids(facts.payload, spec.subject_id_field_path)
        if ids is None:
            return blocked
        return SubjectUniverseOutcome("NONEMPTY" if ids else "EMPTY", ids)
    st = facts.artifact_status
    if st is AS.FAILED:
        return SubjectUniverseOutcome("FAILED")
    if st is AS.UNKNOWN:
        return SubjectUniverseOutcome("UNKNOWN")
    # 六项绑定/证明结构/路径先行校验（留痕口径），准入再判
    binding = _six_binding_ok(spec, facts, source_node)
    ids = extract_subject_ids(facts.payload, spec.subject_id_field_path) \
        if binding and proof_structure_ok(spec) else None
    if st is not AS.COMPLETE or not facts.forward_consumable or not binding \
            or ids is None:
        # PARTIAL 无证明/自报 True/已注册+digest 匹配全在此恒拒（DEV-M14-01：
        # 两可信权威常量 False，通道 B 不存在放行分支）
        return blocked
    return SubjectUniverseOutcome("NONEMPTY" if ids else "EMPTY", ids)


# ================= 阶段4 M05 封闭完整性谓词（B4-08 / 规格 §3.3） =================

M05_UNIVERSE_PREDICATE_ID = "AP-M05-CANDIDATE-UNIVERSE-COMPLETE"
M05_UNIVERSE_PREDICATE_VERSION = "v0.1"
M05_UNIVERSE_SOURCE_NODE_ID = "M05_FIXED_CANDIDATES"   # 规格 §3.1 节点表
M05_UNIVERSE_SUBJECT_ID_FIELD_PATH = "$.candidates[].representative_root_id"
_M05_SUBJECT_REF = "market:m05_fixed_candidate_set"   # M12 M05 verifier 归属字面

# identity 与 eligibility 自洽表（core/contracts/m05.py 合同不变量 3 的
# 本谓词面：BLOCKED/STOPPED_BLOCKED 不在表内，出现即 fail-closed）。
_M05_ELIGIBILITY_BY_IDENTITY = {
    IdentityClassification.FIRST_TIME:
        DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
    IdentityClassification.HISTORICAL_RESTART:
        DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
    IdentityClassification.LIVE_EXISTING:
        DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
}


@dataclass(frozen=True)
class M05UniverseEvaluation:
    universe_ids: tuple[str, ...]
    eligible_ids: tuple[str, ...]
    skipped_live_existing_ids: tuple[str, ...]
    universe_digest: str
    partition_digest: str


def _stage4_universe_digest(preimage: dict[str, Any]) -> str:
    """规范 JSON SHA-256：UTF-8、键排序、无空白、禁 NaN（规格 §3.2 口径；
    前镜像只含 str 与 str 列表，无时间/数值面）。"""
    return hashlib.sha256(json.dumps(
        preimage, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


def _m05_source_ok(source: SubjectUniverseSourceSpec) -> bool:
    if type(source) is not SubjectUniverseSourceSpec \
            or source.source_kind is not SubjectUniverseSourceKind.UPSTREAM_FIXED_ARTIFACT \
            or source.source_rs05_domain is not None \
            or type(source.source_node_id) is not str \
            or source.source_node_id != M05_UNIVERSE_SOURCE_NODE_ID \
            or source.source_producer_module != M05_PRODUCER_MODULE \
            or source.source_artifact_kind != M05_ARTIFACT_KIND \
            or source.source_target_scope_key != MARKET_WIDE_SCOPE_KEY \
            or source.subject_id_field_path != M05_UNIVERSE_SUBJECT_ID_FIELD_PATH:
        return False
    proof = source.field_completeness_proof
    return type(proof) is SubjectUniverseFieldCompletenessSpec \
        and proof.proof_kind \
            is SubjectUniverseCompletenessProofKind.CLOSED_COMPLETENESS_PREDICATE \
        and proof.predicate_id == M05_UNIVERSE_PREDICATE_ID \
        and proof.predicate_version == M05_UNIVERSE_PREDICATE_VERSION \
        and type(proof.predicate_digest) is str \
        and proof_structure_ok(source)


def _m05_binding_ok(payload: FixedCandidateSet, descriptor: AssetDescriptor,
                    source: SubjectUniverseSourceSpec, *, trade_date: date,
                    cutoff_at: datetime, read_semantics: str) -> bool:
    """六项绑定 + descriptor/payload 全绑定（边界见模块头注）。"""
    if type(trade_date) is not date or type(cutoff_at) is not datetime \
            or not is_aware(cutoff_at) or type(read_semantics) is not str:
        return False
    # 六项之 producer/kind/target：声明、descriptor 与 M05 合同常量三方全等
    # （node_id 声明字面已在 _m05_source_ok 核；ref/digest 见下）。
    if descriptor.producer_module != source.source_producer_module \
            or descriptor.artifact_kind != source.source_artifact_kind \
            or descriptor.target_scope_key != source.source_target_scope_key \
            or descriptor.asset_category is not AssetCategory.CORE_AUTHORITATIVE \
            or descriptor.authority_class \
                is not AuthorityClass.CORE_AUTHORITATIVE_RESEARCH \
            or descriptor.write_port is not WritePortKind.RW \
            or descriptor.subject_ref != _M05_SUBJECT_REF \
            or descriptor.scope_version is not None \
            or descriptor.plan_id is not None \
            or descriptor.plan_version is not None \
            or descriptor.scope_tag is not None:
        return False
    # 日期/cutoff/读语义：请求、descriptor、payload 全等（cutoff 不晚于请求，
    # 同包 B reused 绑定口径）；状态只许 COMPLETE/PARTIAL（通道 A 与封闭
    # 谓词证明的通道 B），其余状态的全集不可证明。
    if descriptor.trade_date != trade_date or payload.trade_date != trade_date \
            or type(descriptor.cutoff_at) is not datetime \
            or type(payload.cutoff_at) is not datetime \
            or not is_aware(descriptor.cutoff_at) \
            or not is_aware(payload.cutoff_at) \
            or descriptor.cutoff_at != payload.cutoff_at \
            or descriptor.cutoff_at > cutoff_at \
            or type(descriptor.persisted_at) is not datetime \
            or not is_aware(descriptor.persisted_at) \
            or descriptor.read_semantics != read_semantics \
            or payload.read_semantics != read_semantics \
            or type(payload.artifact_status) is not ArtifactStatus \
            or descriptor.artifact_status is not payload.artifact_status \
            or payload.artifact_status not in (AS.COMPLETE, AS.PARTIAL) \
            or type(payload.digest_publish_eligibility) is not PublishEligibility \
            or descriptor.digest_publish_eligibility \
                is not payload.digest_publish_eligibility:
        return False
    # 版本/自然键/必填身份：合同与摘要 schema 认合同常量，rule 两面全等，
    # 自然键等于 candidate_set_version（M12 M05 verifier 归属面）。
    if descriptor.contract_version != CONTRACT_VERSION_M05 \
            or type(descriptor.rule_version) is not str \
            or descriptor.rule_version != payload.rule_version \
            or is_blank(payload.rule_version) \
            or descriptor.digest_schema_version != M05_DIGEST_SCHEMA_VERSION \
            or payload.digest_schema_version != M05_DIGEST_SCHEMA_VERSION \
            or type(payload.candidate_set_version) is not str \
            or is_implicit_ref(payload.candidate_set_version) \
            or descriptor.natural_version_key != payload.candidate_set_version \
            or payload.directory_view is None \
            or type(payload.hotspot_batch_id) is not str \
            or is_blank(payload.hotspot_batch_id):
        return False
    # 六项之 pinned ref：非隐式且精确等于 M12 分配形（各段 quote safe=""）。
    if type(descriptor.pinned_version_ref) is not str \
            or is_implicit_ref(descriptor.pinned_version_ref) \
            or descriptor.pinned_version_ref != "m12:" + ":".join(quote(str(x), safe="")
                for x in (descriptor.asset_category.value,
                          descriptor.producer_module, descriptor.artifact_kind,
                          descriptor.natural_version_key)):
        return False
    # 六项之 digest：形、descriptor=payload、M05-DIGEST-v2 现场重算全等。
    return type(descriptor.content_digest) is str \
        and is_sha256(descriptor.content_digest) \
        and payload.content_digest == descriptor.content_digest \
        and _compute_m05_content_digest(payload) == descriptor.content_digest


def _evaluate_m05_candidate_universe(
        *, payload: FixedCandidateSet, descriptor: AssetDescriptor,
        source: SubjectUniverseSourceSpec, trade_date: date,
        cutoff_at: datetime, read_semantics: str,
        ) -> M05UniverseEvaluation | None:
    if type(payload) is not FixedCandidateSet \
            or type(descriptor) is not AssetDescriptor \
            or not _m05_source_ok(source) \
            or not _m05_binding_ok(payload, descriptor, source,
                                   trade_date=trade_date, cutoff_at=cutoff_at,
                                   read_semantics=read_semantics):
        return None
    # 路径展开承接 §2.4.1 全量核验：截断/子集/分页信号、未知结构、重复、
    # 空或保留 root、非规范 ID 一律 None；回排序全集 U。
    universe = extract_subject_ids(payload, source.subject_id_field_path)
    if universe is None or type(payload.candidates) is not tuple \
            or len(payload.candidates) != len(universe):
        return None
    eligible: list[str] = []
    skipped: list[str] = []
    for candidate in payload.candidates:
        if type(candidate) is not CandidateCluster:
            return None
        identity = candidate.identity_classification
        eligibility = candidate.downstream_dispatch_eligibility
        # eligibility 只许两值且与 identity 自洽；BLOCKED/STOPPED 与任何
        # 其他 disposition 恒拒。DTO 不变量在此重核，不信构造时点。
        if type(identity) is not IdentityClassification \
                or type(eligibility) is not DownstreamDispatchEligibility \
                or _M05_ELIGIBILITY_BY_IDENTITY.get(identity) is not eligibility \
                or type(candidate.member_root_ids) is not tuple \
                or not candidate.member_root_ids \
                or any(type(m) is not str for m in candidate.member_root_ids) \
                or tuple(sorted(set(candidate.member_root_ids))) \
                    != candidate.member_root_ids \
                or candidate.representative_root_id \
                    not in candidate.member_root_ids \
                or (candidate.resolved_mainline_id is not None
                    if identity is IdentityClassification.FIRST_TIME else
                    type(candidate.resolved_mainline_id) is not str
                    or is_blank(candidate.resolved_mainline_id)):
            return None
        (eligible if eligibility
         is DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION
         else skipped).append(candidate.representative_root_id)
    eligible_ids, skipped_ids = tuple(sorted(eligible)), tuple(sorted(skipped))
    # candidates 与路径展开全等；两分区不交且并集等于 U（静默缩全集恒拒）。
    if tuple(sorted(c.representative_root_id for c in payload.candidates)) \
            != universe \
            or set(eligible_ids) & set(skipped_ids) \
            or tuple(sorted(eligible_ids + skipped_ids)) != universe:
        return None
    common = {"predicate_id": M05_UNIVERSE_PREDICATE_ID,
              "predicate_version": M05_UNIVERSE_PREDICATE_VERSION,
              "subject_id_field_path": M05_UNIVERSE_SUBJECT_ID_FIELD_PATH}
    return M05UniverseEvaluation(
        universe_ids=universe,
        eligible_ids=eligible_ids,
        skipped_live_existing_ids=skipped_ids,
        universe_digest=_stage4_universe_digest(
            {**common, "universe_ids": list(universe)}),
        partition_digest=_stage4_universe_digest(
            {**common, "universe_ids": list(universe),
             "eligible_ids": list(eligible_ids),
             "skipped_live_existing_ids": list(skipped_ids)}))


def evaluate_m05_candidate_universe(
        *, payload: FixedCandidateSet, descriptor: AssetDescriptor,
        source: SubjectUniverseSourceSpec, trade_date: date,
        cutoff_at: datetime, read_semantics: str,
        ) -> M05UniverseEvaluation | None:
    """封闭谓词 AP-M05-CANDIDATE-UNIVERSE-COMPLETE v0.1（规格 §3.3）。

    exact FixedCandidateSet、六项绑定、descriptor/payload digest、path
    无截断无重复、candidates 与路径展开全等、eligibility 两值、两分区
    不交且并集等于 U、identity 与 eligibility 自洽；任一不成立或形状
    无法证明恒回 None（同 _truncation_signal 先例，异常不放行）。
    """
    try:
        return _evaluate_m05_candidate_universe(
            payload=payload, descriptor=descriptor, source=source,
            trade_date=trade_date, cutoff_at=cutoff_at,
            read_semantics=read_semantics)
    except Exception:   # 畸形载荷/描述符无法证明完整，拒识不放行
        return None
