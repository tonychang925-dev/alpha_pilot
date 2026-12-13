"""B2 冻结档位纯函数（阶段2，零 I/O / 零 SQL / 零跨仓 import）。

逐函数转写来源（spec-m07 §1.2/§4，引用前已登记 SHA）：
- mf ``project-control/pan-hou-fu-pan/scripts/market_feedback/market_feedback_calc.py``
  （KB origin/main @ 654a66a72e7e443323fbc624938c8c146c7c15d3）
  SHA-256 0ab901c3e1db1a49bb3d934eddcd244907775aada01784d3a91a8fe1dac6e231
- 生产 ``stock_processing_service/domain/services/market_candidates.py``
  SHA-256 a0f0e22fc8dcefd72c0d07761a1585fcbf9dde33073c16a058efa4fe66b86174
- 生产 ``.../mainline_discovery/nomination_rules.py``
  SHA-256 b942f5abbe5ba33d17f8887e4b96d0991717c6afe2fe8b5bed3c7be00ff3f7fd
- 预登记 ``CH1_PREREG_THRESHOLDS_v0.1.md``
  SHA-256 57dfb50217e38dc682015dd8553c1f9bed2d50dca49be04088d91d65a5f3f42b
- U02 ``M02-U02-市场认可评价.md``
  SHA-256 bc409f1c757893ddde18ec3dcd8f811850566337f76a5d276367285a94d0e77c
- U03 ``M02-U03-综合裁定与审核提名.md``
  SHA-256 c09b9089cc242ea8e0a1a529f32d66077788d56a36cc03392fb4dc6db24c62a6

批复偏离/落点（明文，不冒充原件）：竞争域=M04 全部 verified 官方根+并集成员
（mf 为 843 根/直属，口径差事前登记）；空根保留排名字典（n=0，不改变严格大于
排名）；rank 不可定=None+诊断（原件字符串 UNKNOWN）；久赢理由 secondary 后置、
不计 dedup n；复合归因模型面不用，只转 LEGACY 五类；admitted 中间值不进 DTO。
"""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic
from core.contracts.m07 import (
    B2BasisResult,
    B2Grade,
    B2MarketGradeRecord,
    B2MarketStateRaw,
    EffectiveMarketState,
)

# LEGACY 非题材桶 / 别名逐字转写（mf L184-244；生产 market_candidates.py:52-167）
NON_THEME_BUCKETS: frozenset[str] = frozenset({
    "公告", "其他", "ST板块", "ST相关", "摘帽", "摘帽相关", "新股",
    "重整预期", "业绩增长", "中报预增(非公告)",
})
ALIASES: Mapping[str, str] = {
    "PCB板": "PCB", "金属有色": "有色金属", "医药医疗": "医疗医药",
    "消费": "大消费", "光刻机(胶)": "光刻机", "AI端侧": "端侧AI",
    "核聚变": "可控核聚变", "钨金属": "钨", "江苏苏州": "苏州",
    "分散染料": "染料", "半导体硅片": "硅片",
}
_PLACEHOLDER_RE = re.compile(r"^「.*」相关标的$")

ATTRIBUTED = "ATTRIBUTED"
AMBIGUOUS_ROOT = "AMBIGUOUS_ROOT"
UNMAPPED_ALIAS = "UNMAPPED_ALIAS"
NO_ROOT = "NO_ROOT"
ATTRIB_MEMBERSHIP_ONLY = "ATTRIB_MEMBERSHIP_ONLY"


def normalize_name(name: str) -> str:
    stripped = name.strip()
    return ALIASES.get(stripped, stripped)


def is_placeholder_reason(text: str | None) -> bool:
    if text is None:
        return True
    stripped = text.strip()
    return (
        not stripped
        or stripped == "题材成分股"
        or bool(_PLACEHOLDER_RE.match(stripped))
        or stripped.lower().startswith("derived from")
    )


def attribute_stock(
    *,
    code6: str,
    stock_roots: Mapping[str, str],
    jiuyan_field_names: Sequence[str | None],
    ths_rows: Sequence[Any],
) -> tuple[str, str | None]:
    """单股主驱动五类。stock_roots: root_id -> root_name（该股所属竞争域根）。"""
    if not stock_roots:
        return (NO_ROOT, None)
    by_normalized: dict[str, set[str]] = {}
    for root_id, root_name in stock_roots.items():
        by_normalized.setdefault(normalize_name(root_name), set()).add(root_id)

    had_reason = False
    jiuyan_hits: set[str] = set()
    for field_name in jiuyan_field_names:
        if field_name is None:
            continue
        name = field_name.strip()
        if not name or name in NON_THEME_BUCKETS:
            continue  # 非题材桶直接跳过，且不置 had_reason
        had_reason = True
        jiuyan_hits |= by_normalized.get(normalize_name(name), set())

    ths_hits: set[str] = set()
    for row in ths_rows:
        tags = [t.strip() for t in row.reason_tags if isinstance(t, str) and t.strip()]
        if not tags and is_placeholder_reason(row.reason_raw):
            continue
        had_reason = True
        for tag in tags:
            ths_hits |= by_normalized.get(normalize_name(tag), set())

    for hits in (jiuyan_hits, ths_hits):  # 韭研优先：只要有命中就定类
        if len(hits) == 1:
            return (ATTRIBUTED, next(iter(hits)))
        if len(hits) > 1:
            return (AMBIGUOUS_ROOT, None)
    return (UNMAPPED_ALIAS if had_reason else ATTRIB_MEMBERSHIP_ONLY, None)


def b2_grade(n: int, market_n: int, rank: int) -> B2Grade:
    """预登记 §1 精确顺序：LARGE 先于 SMALL；Decimal 占比，不用 float。"""
    if n >= 15 or (market_n > 0 and Decimal(n) / Decimal(market_n) >= Decimal("0.15")):
        return B2Grade.LARGE_BOARD_EFFECT
    if n >= 5 and rank <= 3:
        return B2Grade.BOARD_EFFECT
    if 2 <= n <= 4:
        return B2Grade.SMALL_COHESION
    if n == 1:
        return B2Grade.SINGLE_STOCK
    if n == 0:
        return B2Grade.NONE
    return B2Grade.UNCLASSIFIED_N5_RANK_GT3


def competition_ranks(counts: Mapping[str, int]) -> dict[str, int]:
    """r=1+严格大于本根 n 的根数；并列同名次。"""
    # 等价 O(n log n)：同值同名次，名次=1+严格大于者数
    ordered = sorted(counts.values(), reverse=True)
    rank_by_value: dict[int, int] = {}
    for i, v in enumerate(ordered):
        rank_by_value.setdefault(v, i + 1)
    return {root: rank_by_value[n] for root, n in counts.items()}


def scenario_counts(
    *,
    members: Mapping[str, frozenset[str]],
    limit_up_set: frozenset[str],
    attributions: Mapping[str, tuple[str, str | None]],
) -> tuple[dict[str, int], dict[str, int], int]:
    raw = {root: len(stocks & limit_up_set) for root, stocks in members.items()}
    dedup = {root: 0 for root in members}
    for stock in limit_up_set:
        kind, primary = attributions.get(stock, (NO_ROOT, None))
        if kind == ATTRIBUTED and primary in dedup:
            dedup[primary] += 1
    return raw, dedup, len(limit_up_set)


def _basis_state(grade: B2Grade) -> B2MarketStateRaw:
    if grade is B2Grade.UNKNOWN:
        return B2MarketStateRaw.UNKNOWN
    if grade is B2Grade.LARGE_BOARD_EFFECT:
        return B2MarketStateRaw.LARGE_BOARD_EFFECT
    if grade is B2Grade.BOARD_EFFECT:
        return B2MarketStateRaw.BOARD_EFFECT
    if grade in (B2Grade.SMALL_COHESION, B2Grade.UNCLASSIFIED_N5_RANK_GT3):
        return B2MarketStateRaw.PARTIAL
    return B2MarketStateRaw.SINGLE_OR_BELOW  # SINGLE / NONE


def b2_market_state_raw(
    raw: B2BasisResult, dedup: B2BasisResult, *, has_market_evidence: bool
) -> B2MarketStateRaw:
    """双口径取强（mf L320-341 / nomination_rules.py:70-93）。"""
    if not has_market_evidence:
        return B2MarketStateRaw.UNKNOWN
    strength = {
        B2MarketStateRaw.LARGE_BOARD_EFFECT: 4,
        B2MarketStateRaw.BOARD_EFFECT: 3,
        B2MarketStateRaw.PARTIAL: 2,
        B2MarketStateRaw.SINGLE_OR_BELOW: 1,
    }
    states = [s for s in (_basis_state(raw.grade), _basis_state(dedup.grade))
              if s is not B2MarketStateRaw.UNKNOWN]
    if not states:
        return B2MarketStateRaw.UNKNOWN
    return max(states, key=lambda s: strength[s])


def b2_effective_market_state(state: B2MarketStateRaw) -> EffectiveMarketState:
    """U03 分组；代码字面 SINGLE_OR_BELOW 等同 U03 的 WEAK，不改 B2 原始字面。"""
    return {
        B2MarketStateRaw.LARGE_BOARD_EFFECT: EffectiveMarketState.STRONG,
        B2MarketStateRaw.BOARD_EFFECT: EffectiveMarketState.STRONG,
        B2MarketStateRaw.PARTIAL: EffectiveMarketState.MEDIUM,
        B2MarketStateRaw.SINGLE_OR_BELOW: EffectiveMarketState.WEAK,
        B2MarketStateRaw.UNKNOWN: EffectiveMarketState.UNKNOWN,
    }[state]


def _basis(n_lo, unknown, N_lo, N_hi, rank_lo, rank_hi) -> B2BasisResult:
    grade_lo = b2_grade(n_lo, N_lo, rank_lo)
    grade_hi = b2_grade(n_lo + unknown, N_hi, rank_hi)
    return B2BasisResult(
        n_lo=n_lo, unknown=unknown, N_lo=N_lo, N_hi=N_hi,
        rank_lo=rank_lo, rank_hi=rank_hi,
        rank=rank_lo if rank_lo == rank_hi else None,
        grade_lo=grade_lo, grade_hi=grade_hi,
        grade=grade_lo if grade_lo is grade_hi else B2Grade.UNKNOWN,
    )


def compute_b2_universe(
    *,
    root_members: Mapping[str, tuple[str, ...]],
    root_names: Mapping[str, str],
    df07_rows: Sequence[Any],
    jiuyan_field_names_by_code6: Mapping[str, tuple[str | None, ...]],
    ths_rows: Sequence[Any],
    rank_universe_ref: str,
    df07_content_hash: str,
    ths_content_hash: str,
    jiuyan_batch_id: str,
    jiuyan_source_sha256: str,
) -> Mapping[str, B2MarketGradeRecord]:
    """全域 B2 记录（local_only=False；候选语义由引擎标注）。

    调用方须先保证 DF-07/韭研/同花顺读可信；成员不在事实宇宙、code6/stock_id
    重复、根名缺失在此硬拒（ValueError 带诊断码），绝不静默当非涨停。
    """
    facts: dict[str, Any] = {}
    code6_seen: dict[str, str] = {}
    for row in df07_rows:
        if row.stock_id in facts:
            raise ValueError(f"M07_B2_DF07_DUPLICATE_STOCK:{row.stock_id}")
        if row.code6 in code6_seen:
            raise ValueError(f"M07_B2_DF07_DUPLICATE_CODE6:{row.code6}")
        facts[row.stock_id] = row
        code6_seen[row.code6] = row.stock_id
    for root_id, stocks in root_members.items():
        if root_id not in root_names or not root_names[root_id].strip():
            raise ValueError(f"M07_B2_ROOT_NAME_MISSING:{root_id}")
        missing = sorted(set(stocks) - set(facts))
        if missing:
            raise ValueError(f"M07_B2_MEMBER_FACT_MISSING:{root_id}:{','.join(missing)}")

    st_true = {sid for sid, r in facts.items() if r.is_st is True}
    lu = frozenset(sid for sid, r in facts.items()
                   if r.status == "LIMIT_UP" and r.is_st is False)
    unk = frozenset(
        sid for sid, r in facts.items()
        if sid not in st_true
        and (r.status == "UNKNOWN" or (r.status == "LIMIT_UP" and r.is_st is None))
    )
    members: dict[str, frozenset[str]] = {}
    st_excluded: dict[str, int] = {}
    for root_id, stocks in root_members.items():
        unique = set(stocks)
        members[root_id] = frozenset(unique - st_true)
        st_excluded[root_id] = len(unique & st_true)

    ths_by_code: dict[str, list[Any]] = {}
    for row in ths_rows:
        ths_by_code.setdefault(row.code6, []).append(row)
    roots_by_stock: dict[str, dict[str, str]] = {}
    for rid, stocks in members.items():
        for sid in stocks:
            roots_by_stock.setdefault(sid, {})[rid] = root_names[rid]
    attributions: dict[str, tuple[str, str | None]] = {}
    for sid in lu | unk:  # 归因目标 LU∪unknown，否则 dedup hi 系统性错误
        code6 = facts[sid].code6
        attributions[sid] = attribute_stock(
            code6=code6,
            stock_roots=roots_by_stock.get(sid, {}),
            jiuyan_field_names=jiuyan_field_names_by_code6.get(code6, ()),
            ths_rows=tuple(ths_by_code.get(code6, ())),
        )

    raw_lo, dd_lo, N_lo = scenario_counts(members=members, limit_up_set=lu, attributions=attributions)
    raw_hi, dd_hi, N_hi = scenario_counts(members=members, limit_up_set=lu | unk, attributions=attributions)
    ranks = (competition_ranks(raw_lo), competition_ranks(raw_hi),
             competition_ranks(dd_lo), competition_ranks(dd_hi))

    records: dict[str, B2MarketGradeRecord] = {}
    for root_id in sorted(members):
        raw = _basis(raw_lo[root_id], len(members[root_id] & unk), N_lo, N_hi,
                     ranks[0][root_id], ranks[1][root_id])
        dedup = _basis(dd_lo[root_id], dd_hi[root_id] - dd_lo[root_id], N_lo, N_hi,
                       ranks[2][root_id], ranks[3][root_id])
        assert raw.n_lo + raw.unknown == raw_hi[root_id]
        has_evidence = len(members[root_id]) > 0
        q09 = B2Grade.UNCLASSIFIED_N5_RANK_GT3 in (
            raw.grade_lo, raw.grade_hi, dedup.grade_lo, dedup.grade_hi)
        diags: list[Diagnostic] = [Diagnostic(
            code="M07_B2_JYHF_SECONDARY_NOT_SUPPLIED_STAGE2",
            field="b2_market_grade", key=(root_id,),
            message="久赢理由只作 secondary、本轮后置未供应；dedup n 不受影响，secondary 不完整")]
        for basis_name, basis in (("raw", raw), ("dedup", dedup)):
            if basis.rank is None:
                diags.append(Diagnostic(
                    code="M07_B2_RANK_UNDETERMINED", field="b2_market_grade",
                    key=(root_id, basis_name, str(basis.rank_lo), str(basis.rank_hi)),
                    message=f"{basis_name} 竞争排名 lo={basis.rank_lo} hi={basis.rank_hi} 不可定，rank=None"))
        if q09:
            diags.append(Diagnostic(
                code="M07_B2_Q09_PENDING", field="b2_market_grade", key=(root_id,),
                message="Q-09 任一口径/情形 UNCLASSIFIED_N5_RANK_GT3；PARTIAL→MEDIUM 试运行 pending，不称已冻结"))
        if not has_evidence:
            diags.append(Diagnostic(
                code="M07_B2_NO_MARKET_EVIDENCE", field="b2_market_grade", key=(root_id,),
                message="剔 ST 后成员为空；has_market_evidence=False，不等于 NONE"))
        records[root_id] = B2MarketGradeRecord(
            root_id=root_id, root_name=root_names[root_id],
            rank_universe_ref=rank_universe_ref,
            rank_universe_root_count=len(members),
            member_count_after_st_exclusion=len(members[root_id]),
            st_excluded_count=st_excluded[root_id],
            has_market_evidence=has_evidence, raw=raw, dedup=dedup,
            market_state_raw=b2_market_state_raw(raw, dedup, has_market_evidence=has_evidence),
            q09_pending=q09, local_only=False, isolation_label=None,
            df07_content_hash=df07_content_hash, ths_content_hash=ths_content_hash,
            jiuyan_batch_id=jiuyan_batch_id, jiuyan_source_sha256=jiuyan_source_sha256,
            diagnostics=tuple(diags),
        )
    return records


__all__ = [
    "ALIASES", "NON_THEME_BUCKETS", "attribute_stock", "b2_effective_market_state",
    "b2_grade", "b2_market_state_raw", "competition_ranks", "compute_b2_universe",
    "is_placeholder_reason", "normalize_name", "scenario_counts",
]
