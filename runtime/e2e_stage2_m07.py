"""AlphaPilot 阶段2 M07 装配：真 M12 pinned 读、绑定事实口、保存+回读。

只接 M05_CANDIDATE；Live/workshop 适配层 BLOCKED 登记。5432 只读由 M01 适配器
保证，写入只经调用方注入的隔离 schema M12Service。零 mock/fallback：绑定口只
复用同 date/purpose/batch/targets 的真实不可变快照，不符拒识。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from typing import Any, Sequence

from core.contracts.m01 import Diagnostic, OfficialL1CatalogSnapshot
from core.contracts.m04 import OfficialRootFundingScope
from core.contracts.m05 import M05_ARTIFACT_KIND, ArtifactStatus, CandidateCluster, FixedCandidateSet, SaveStatus
from core.contracts.m07 import (
    ARTIFACT_KIND_M07, CONTRACT_VERSION_FROZEN, M07_PARAMETER_VERSION_B2,
    M07_RULE_VERSION, HistoricalM07SliceView, LiveExistingScopeSnapshotView,
    LiveScopeReadStatus, M07HandoverReceipt, MarketRecognitionRunRequest,
    PinnedM03ResultView, PinnedM04OfficialScopeView, PinnedM05CandidateSetView,
    ScopeGranularity, ScopeSourceKind, TargetScopeRef,
)
from core.contracts.m12 import (
    M12_ERROR_CODES, AssetCategory, AuthorityClass, CallerKind, ExecutionContext,
    ExecutionMode, OperationChannel, PinnedAssetReadRequest, VerifiedCallerPrincipal,
    WritePortKind,
)
from engines.support_engine.rs05_internal_anchor import ANCHOR_CUTOFF_AT
from engines.theme_engine.m04_root_evidence import compute_content_digest as m04_digest
from engines.theme_engine.m05_hotspot_discovery import compute_content_digest as m05_digest
from engines.theme_engine.m07_market_recognition import (
    build_m12_artifact_save_request, compute_content_digest as m07_digest,
    run_m07_market_recognition,
)

M04_KIND = "OFFICIAL_ROOT_FUNDING_SCOPE"
UNKNOWN_CODE = "STAGE2_UNKNOWN_UPSTREAM_DIAGNOSTIC"
_KNOWN = frozenset(M12_ERROR_CODES | {
    "MULTI_ROOT", "CYCLE", "TAXONOMY_CYCLE", "UNRESOLVED", "NO_PARENT",
    "NON_OFFICIAL_TERMINAL", "MULTI_PARENT", "NON_NUMERIC_KEY",
    "M07_B2_Q09_PENDING", "M07_B2_RANK_UNDETERMINED", "SCOPE_NOT_VERIFIED",
})


def _cross(diags) -> tuple[Diagnostic, ...]:
    out = []
    for d in diags or ():
        out.append(d if d.code in _KNOWN or d.code.startswith(("M04_", "M05_", "M07_", "M12_"))
                   else Diagnostic(UNKNOWN_CODE, f"original_code={d.code}; {d.message}",
                                   field=d.field, key=d.key))
    return tuple(out)


def make_m07_context(*, run_id: str, correlation_id: str, trade_date: date,
                     purpose: str, cutoff_at: datetime = ANCHOR_CUTOFF_AT) -> ExecutionContext:
    principal = VerifiedCallerPrincipal(
        principal_id="M07", caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({"M07"}),
        allowed_artifact_kinds_by_module={"M07": frozenset({ARTIFACT_KIND_M07})},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}))
    return ExecutionContext(
        run_id=run_id, correlation_id=correlation_id, verified_caller_principal=principal,
        caller_id="M07", caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode=ExecutionMode.PRODUCTION_LOCAL, trade_date=trade_date,
        cutoff_at=cutoff_at, read_semantics="CURRENT_READ", purpose=purpose)


class M12M07ReadAdapter:
    """每 pinned ref 真读一次并绑定；save_status/ref 只取 descriptor/行。"""

    def __init__(self, service: Any, *, context: ExecutionContext,
                 catalog_snapshot: OfficialL1CatalogSnapshot,
                 df07_snapshot: Any = None) -> None:
        self._service, self._context, self._catalog = service, context, catalog_snapshot
        self._df07 = df07_snapshot
        self._cache: dict[tuple[str, str], Any] = {}

    def _read(self, ref: str, module: str, kind: str):
        key = (module, ref)
        if key not in self._cache:
            self._cache[key] = self._service.read_pinned_asset(PinnedAssetReadRequest(
                context=self._context, operation_channel=OperationChannel.READ_PINNED,
                pinned_version_ref=ref, expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
                expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                expected_producer_module=module, expected_artifact_kind=kind))
        return self._cache[key]

    def _check(self, result, ref, module, kind, payload_type, digest_fn, target=None):
        d, p = result.descriptor, result.payload_view
        problems = []
        if result.read_status is not ArtifactStatus.COMPLETE:
            problems.append(f"read_status={result.read_status}")
        if result.save_status is not SaveStatus.SAVED:
            problems.append(f"save_status={result.save_status}")
        if result.pinned_version_ref != ref:
            problems.append("ref 回显不符")
        if d is None or type(p) is not payload_type:
            problems.append("descriptor/payload 精确类型不符")
            return problems
        if (d.producer_module, d.artifact_kind, d.pinned_version_ref) != (module, kind, ref):
            problems.append("descriptor 归属不符")
        if d.trade_date != self._context.trade_date or p.trade_date != d.trade_date:
            problems.append("混合日")
        if d.cutoff_at > self._context.cutoff_at or p.cutoff_at != d.cutoff_at:
            problems.append("cutoff 不符/越界")
        if d.read_semantics != "CURRENT_READ" or p.read_semantics != "CURRENT_READ":
            problems.append("read_semantics 非 CURRENT_READ")
        if target is not None and d.target_scope_key != target:
            problems.append(f"target_scope_key={d.target_scope_key!r}")
        if d.content_digest != p.content_digest or digest_fn(p) != p.content_digest:
            problems.append("descriptor/payload/重算摘要不符")
        return problems

    def read_pinned_m05_candidate_set(self, *, pinned_version_ref: str, purpose: str) -> PinnedM05CandidateSetView:
        if purpose != self._context.purpose:
            return PinnedM05CandidateSetView(ArtifactStatus.BLOCKED, None, None, None,
                (Diagnostic("M07_M05_SET_ADMISSION_DENIED", "purpose 与绑定 context 不符"),))
        r = self._read(pinned_version_ref, "M05", M05_ARTIFACT_KIND)
        problems = self._check(r, pinned_version_ref, "M05", M05_ARTIFACT_KIND,
                               FixedCandidateSet, m05_digest, target="MARKET_WIDE")
        if problems:
            status = ArtifactStatus.FAILED if r.read_status is ArtifactStatus.FAILED else ArtifactStatus.BLOCKED
            return PinnedM05CandidateSetView(status, None, None, None,
                (*_cross(r.diagnostics), Diagnostic("M07_M05_SET_ADMISSION_DENIED", "; ".join(problems))))
        return PinnedM05CandidateSetView(ArtifactStatus.COMPLETE, r.save_status,
                                         r.descriptor.pinned_version_ref, r.payload_view,
                                         _cross(r.diagnostics))

    def read_pinned_m04_official_root_scope(self, *, pinned_version_ref: str, purpose: str) -> PinnedM04OfficialScopeView:
        def view(status, diags, **kw):
            base = dict(read_status=status, save_status=None, pinned_version_ref=None,
                        trade_date=None, cutoff_at=None, read_semantics=None,
                        artifact_kind=M04_KIND, artifact_status=status, diagnostics=diags)
            base.update(kw)
            return PinnedM04OfficialScopeView(**base)
        if purpose != self._context.purpose:
            return view(ArtifactStatus.BLOCKED, (Diagnostic("M07_SCOPE_UNRESOLVED", "purpose 不符"),))
        r = self._read(pinned_version_ref, "M04", M04_KIND)
        problems = self._check(r, pinned_version_ref, "M04", M04_KIND,
                               OfficialRootFundingScope, m04_digest, target="MARKET_WIDE")
        if problems:
            status = ArtifactStatus.FAILED if r.read_status is ArtifactStatus.FAILED else ArtifactStatus.BLOCKED
            return view(status, (*_cross(r.diagnostics),
                                 Diagnostic("M07_SCOPE_UNRESOLVED", "; ".join(problems))))
        p, d = r.payload_view, r.descriptor
        payload_status = ArtifactStatus(p.artifact_status.value)
        diags = list(_cross((*r.diagnostics, *p.diagnostics)))
        if payload_status is ArtifactStatus.FAILED:
            return view(ArtifactStatus.FAILED, tuple(diags), artifact_status=payload_status)
        if payload_status in (ArtifactStatus.BLOCKED, ArtifactStatus.NOT_EVALUABLE):
            return view(ArtifactStatus.BLOCKED, tuple(diags), artifact_status=payload_status)
        if p.directory_view is None:
            return view(ArtifactStatus.BLOCKED, (*diags, Diagnostic(
                "M07_B2_M04_DIRECTORY_VIEW_MISSING", "M04 directory_view 为空")))
        # F-13 逐码：MULTI_ROOT/CYCLE（及 TAXONOMY_CYCLE，批复字面只写 CYCLE，扩展明文）
        # 映不到官方根即 BLOCKED；UNRESOLVED 等不猜进 conflicted，原码透传。
        fatal = [x for x in p.diagnostics if x.code in ("MULTI_ROOT", "CYCLE", "TAXONOMY_CYCLE")]
        if fatal:
            return view(ArtifactStatus.BLOCKED, (*diags, Diagnostic(
                "M07_F13_UNMAPPABLE_ROOT_CONFLICT",
                f"MULTI_ROOT/CYCLE/TAXONOMY_CYCLE 共 {len(fatal)} 条映不到官方根，F-13 BLOCKED 登记")))
        if self._catalog.content_identity != p.directory_view.catalog:
            return view(ArtifactStatus.BLOCKED, (*diags, Diagnostic(
                "M07_B2_CATALOG_IDENTITY_MISMATCH", "catalog content_identity 与 M04 directory_view.catalog 不符")))
        names = {row.subject_key: row.subject_name for row in self._catalog.rows}
        # 真数据身份边界（2026-12-13 探针实测）：M04 成员是裸 6 位码，
        # 日线/DF-07 是带后缀 stock_id。只许用同一 DF-07 快照已核的
        # code6->stock_id 唯一映射规范化；缺快照/缺成员/碰撞一律 BLOCKED，
        # 不按代码前缀猜市场。M04 落库资产本身不改写。
        if self._df07 is None or self._df07.status != "COMPLETE" \
                or self._df07.trade_date != self._context.trade_date:
            return view(ArtifactStatus.BLOCKED, (*diags, Diagnostic(
                "M07_B2_DF07_NOT_SUPPLIED",
                "M04 裸码成员需要同一日 COMPLETE DF-07 唯一身份映射")))
        by_code6: dict[str, str] = {}
        for row in self._df07.rows:
            if row.code6 in by_code6 and by_code6[row.code6] != row.stock_id:
                return view(ArtifactStatus.BLOCKED, (*diags, Diagnostic(
                    "M07_B2_DF07_DUPLICATE_CODE6", f"code6 {row.code6} 跨市场碰撞")))
            by_code6[row.code6] = row.stock_id
        fact_ids = set(by_code6.values())
        def canonical(stock_id: str) -> str | None:
            if stock_id in fact_ids:
                return stock_id
            return by_code6.get(stock_id) if len(stock_id) == 6 else None
        seen: dict[str, tuple[str, ...]] = {}
        conflicted: set[str] = set()
        entries: list[tuple[str, tuple[str, ...]]] = []
        for scope in p.verified_root_scopes:
            rid = scope.verified_l1_root_id
            mapped = {sid: canonical(sid) for sid in scope.deduplicated_stock_ids}
            missing = sorted(sid for sid, value in mapped.items() if value is None)
            if missing:
                return view(ArtifactStatus.BLOCKED, (*diags, Diagnostic(
                    "M07_B2_MEMBER_FACT_MISSING",
                    f"M04 成员不在 DF-07 事实宇宙: {missing[:20]}（共 {len(missing)}）",
                    key=(rid,))))
            stocks = tuple(sorted(set(mapped.values())))
            if rid in seen and seen[rid] != stocks:
                conflicted.add(rid)
                entries.append((rid, stocks))  # 保留冲突面，引擎 S4b/B2 宇宙阻断
            elif rid in seen:
                diags.append(Diagnostic("M07_M04_DUPLICATE_ROOT_SAME_MEMBERS",
                                        f"同根重复成员一致，规范化一根: {rid}", key=(rid,)))
            else:
                seen[rid] = stocks
                entries.append((rid, stocks))
        missing = sorted(rid for rid in seen if not names.get(rid, "").strip())
        if missing:
            return view(ArtifactStatus.BLOCKED, (*diags, Diagnostic(
                "M07_B2_ROOT_NAME_MISSING", f"verified 根缺根名: {missing[:20]}")))
        return PinnedM04OfficialScopeView(
            read_status=ArtifactStatus.COMPLETE, save_status=r.save_status,
            pinned_version_ref=d.pinned_version_ref, trade_date=p.trade_date,
            cutoff_at=p.cutoff_at, read_semantics=p.read_semantics, artifact_kind=M04_KIND,
            artifact_status=payload_status, verified_root_stock_map=tuple(entries),
            conflicted_root_ids=tuple(sorted(conflicted)), diagnostics=tuple(diags),
            content_digest=d.content_digest, directory_view=p.directory_view,
            root_name_map=tuple(sorted((rid, names[rid]) for rid in seen)))

    # 首轮可选缺失如实 / Live 不触：适配层 BLOCKED 登记，不返回假空
    def read_pinned_m03_result(self, *, pinned_version_ref: str, purpose: str) -> PinnedM03ResultView:
        return PinnedM03ResultView(ArtifactStatus.BLOCKED, None, None, None, None, None,
            None, None, None, ArtifactStatus.BLOCKED,
            diagnostics=(Diagnostic("M07_M03_NOT_SUPPLIED_STAGE2", "M03 首轮可选缺失如实"),))

    def read_live_existing_scope_snapshot(self, *, snapshot_version: str, trade_date: date,
                                          mainline_id: str, purpose: str) -> LiveExistingScopeSnapshotView:
        return LiveExistingScopeSnapshotView(
            LiveScopeReadStatus.BLOCKED, None, trade_date, None, "CURRENT_READ",
            mainline_id, None, None, None,
            diagnostics=(Diagnostic("M07_LIVE_SCOPE_ADMISSION_DENIED",
                                    "Live 口阶段2不触，适配层 BLOCKED 登记"),))

    def read_pinned_historical_m07_slice(self, *, pinned_version_ref: str, purpose: str) -> HistoricalM07SliceView:
        return HistoricalM07SliceView(ArtifactStatus.BLOCKED, None, None, None, None, None, None,
            diagnostics=(Diagnostic("M07_HISTORY_NOT_SUPPLIED_STAGE2", "历史 M07 首轮可选缺失如实"),))


class BoundM07MarketFactsPort:
    """真实 M01 桥的绑定包装：DF-07/韭研/同花顺/日历同键只真读一次。"""

    def __init__(self, bridge: Any, *, trade_date: date, purpose: str) -> None:
        self._b, self._date, self._purpose = bridge, trade_date, purpose
        self._cache: dict[tuple, Any] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._b, name)

    def _once(self, key, fn):
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    def _guard(self, trade_date, purpose):
        if trade_date != self._date or purpose != self._purpose:
            raise ValueError("绑定事实口拒识：date/purpose 与装配绑定不符")

    def read_df07_limit_facts(self, *, trade_date, purpose):
        self._guard(trade_date, purpose)
        return self._once(("df07", trade_date, purpose),
                          lambda: self._b.read_df07_limit_facts(trade_date=trade_date, purpose=purpose))

    def read_ths_hot_reasons(self, *, trade_date, stock_codes, purpose):
        self._guard(trade_date, purpose)
        codes = tuple(stock_codes)
        return self._once(("ths", trade_date, codes, purpose),
                          lambda: self._b.read_ths_hot_reasons(trade_date=trade_date, stock_codes=codes, purpose=purpose))

    def read_jiuyan_batch(self, *, trade_date, batch_id, purpose):
        self._guard(trade_date, purpose)
        return self._once(("jiuyan", trade_date, batch_id, purpose),
                          lambda: self._b.read_jiuyan_batch(trade_date=trade_date, batch_id=batch_id, purpose=purpose))

    def read_calendar(self, *, exchange, start_date, end_date, purpose):
        return self._once(("cal", exchange, start_date, end_date, purpose),
                          lambda: self._b.read_calendar(exchange=exchange, start_date=start_date,
                                                        end_date=end_date, purpose=purpose))


class M12M07SaveAdapter:
    """逐候选绑定不可变 request；逐字段核、真保存、强制 pinned readback。"""

    def __init__(self, service: Any, *, context: ExecutionContext,
                 request: MarketRecognitionRunRequest) -> None:
        self._service, self._context, self._request = service, context, request
        self.last_receipt = None
        self.last_readback = None

    def save_market_recognition_result(self, result, *, m12_context: object,
                                       run_id: str, cutoff_at: datetime) -> M07HandoverReceipt:
        req, tsr = self._request, self._request.target_scope_ref
        problems = []
        if tsr.scope_source_kind is not ScopeSourceKind.M05_CANDIDATE:
            problems.append("Live/workshop 请求适配层 BLOCKED")
        checks = {
            "run_id": (run_id, req.run_id), "cutoff": (cutoff_at, req.cutoff_at),
            "trade_date": (result.trade_date, req.trade_date),
            "result_cutoff": (result.cutoff_at, req.cutoff_at),
            "contract": (result.contract_version, req.contract_version),
            "rule": (result.rule_version, req.rule_version),
            "parameter": (result.parameter_version, req.parameter_version),
            "scope_kind": (result.scope_source_kind, tsr.scope_source_kind),
            "scope_id": (result.scope_id, tsr.scope_id),
            "scope_version": (result.scope_version, tsr.scope_version),
            "representative": (result.representative_root_id, tsr.representative_root_id),
            "members": (tuple(sorted(set(result.member_root_ids))), tuple(sorted(set(tsr.member_root_ids)))),
        }
        problems += [k for k, (a, b) in checks.items() if a != b]
        for ref in (tsr.m05_pinned_version_ref, req.m04_official_scope_pinned_ref,
                    f"m01:jiuyan:{req.jiuyan_batch_id}:{req.jiuyan_source_sha256}"):
            if ref not in result.upstream_pinned_refs:
                problems.append(f"upstream 缺 {ref}")
        if result.b2_market_grade is not None and result.b2_market_grade.root_id != tsr.representative_root_id:
            problems.append("B2 root 非代表根")
        if not result.representative_root_id or result.scope_coverage_state is None:
            problems.append("C2 None scope 不保存")
        if m12_context is not self._context:
            problems.append("context 非装配绑定对象")
        if problems:
            return M07HandoverReceipt(SaveStatus.SAVE_FAILED, None, None,
                error_code="M07_REQUEST_BINDING_MISMATCH",
                diagnostics=(Diagnostic("M07_REQUEST_BINDING_MISMATCH", "; ".join(problems)),))
        receipt = self._service.save_artifact(build_m12_artifact_save_request(
            result=result, m12_context=self._context, request=req))
        self.last_receipt = receipt
        if receipt.save_status is not SaveStatus.SAVED:
            return M07HandoverReceipt(SaveStatus.SAVE_FAILED, None, None,
                                      error_code=receipt.error_code,
                                      diagnostics=_cross(receipt.diagnostics))
        readback = self._service.read_pinned_asset(PinnedAssetReadRequest(
            context=self._context, operation_channel=OperationChannel.READ_PINNED,
            pinned_version_ref=receipt.pinned_version_ref,
            expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
            expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            expected_producer_module="M07", expected_artifact_kind=ARTIFACT_KIND_M07))
        self.last_readback = readback
        d, p = readback.descriptor, readback.payload_view
        expected = replace(result, publish_eligibility=result.digest_publish_eligibility)
        ok = (readback.read_status is ArtifactStatus.COMPLETE and d is not None
              and d.persisted_at == receipt.persisted_at
              and d.target_scope_key == result.representative_root_id
              and d.subject_ref == f"root:{result.representative_root_id}"
              and d.content_digest == result.content_digest
              and p == expected and m07_digest(p) == result.content_digest)
        if not ok:
            return M07HandoverReceipt(SaveStatus.SAVE_FAILED, None, None,
                error_code="M07_M12_SAVE_FAILED",
                diagnostics=(*_cross(readback.diagnostics), Diagnostic(
                    "M07_M12_SAVE_FAILED", "pinned readback 逐字段/persisted_at 不符")))
        return M07HandoverReceipt(SaveStatus.SAVED, receipt.pinned_version_ref,
                                  receipt.echoed_content_digest,
                                  idempotent_reused=receipt.idempotent_reused,
                                  diagnostics=_cross(receipt.diagnostics))


def build_m07_request_for_candidate(
    candidate: CandidateCluster, *, candidate_set_version: str, trade_date: date,
    run_id: str, purpose: str, m05_pinned_version_ref: str,
    m04_official_scope_pinned_ref: str, jiuyan_batch_id: str,
    jiuyan_source_sha256: str, cutoff_at: datetime = ANCHOR_CUTOFF_AT,
) -> MarketRecognitionRunRequest:
    members = tuple(sorted(set(candidate.member_root_ids)))
    rep = candidate.representative_root_id
    return MarketRecognitionRunRequest(
        trade_date=trade_date, cutoff_at=cutoff_at, run_id=run_id, purpose=purpose,
        target_scope_ref=TargetScopeRef(
            scope_source_kind=ScopeSourceKind.M05_CANDIDATE,
            scope_id=f"m05-candidate:{rep}:{'-'.join(members)}",
            scope_version=candidate_set_version,
            scope_granularity=(ScopeGranularity.SINGLE_ROOT if len(members) == 1
                               else ScopeGranularity.AGGREGATE_CONCEPT),
            representative_root_id=rep, member_root_ids=members,
            m05_pinned_version_ref=m05_pinned_version_ref),
        calendar_exchange="SSE",
        m04_official_scope_pinned_ref=m04_official_scope_pinned_ref,
        read_semantics="CURRENT_READ", rule_version=M07_RULE_VERSION,
        parameter_version=M07_PARAMETER_VERSION_B2,
        contract_version=CONTRACT_VERSION_FROZEN,
        persist_to_m12=True, persist_withheld=True,
        jiuyan_batch_id=jiuyan_batch_id, jiuyan_source_sha256=jiuyan_source_sha256)


def run_m07_for_candidates(
    candidates: Sequence[CandidateCluster], *, service: Any, context: ExecutionContext,
    catalog_snapshot: OfficialL1CatalogSnapshot, m01_bridge: Any,
    candidate_set_version: str, m05_pinned_version_ref: str,
    m04_official_scope_pinned_ref: str, jiuyan_batch_id: str,
    jiuyan_source_sha256: str,
) -> tuple[tuple[Any, M12M07SaveAdapter], ...]:
    """逐候选新建 save adapter 绑定该候选 request；回 (output, adapter) 留真回执。"""
    facts = BoundM07MarketFactsPort(m01_bridge, trade_date=context.trade_date, purpose=context.purpose)
    df07 = facts.read_df07_limit_facts(trade_date=context.trade_date, purpose=context.purpose)
    read_adapter = M12M07ReadAdapter(
        service, context=context, catalog_snapshot=catalog_snapshot,
        df07_snapshot=df07)
    outputs = []
    for candidate in candidates:
        request = build_m07_request_for_candidate(
            candidate, candidate_set_version=candidate_set_version,
            trade_date=context.trade_date, run_id=context.run_id, purpose=context.purpose,
            m05_pinned_version_ref=m05_pinned_version_ref,
            m04_official_scope_pinned_ref=m04_official_scope_pinned_ref,
            jiuyan_batch_id=jiuyan_batch_id, jiuyan_source_sha256=jiuyan_source_sha256,
            cutoff_at=context.cutoff_at)
        saver = M12M07SaveAdapter(service, context=context, request=request)
        output = run_m07_market_recognition(
            request, m01_port=facts, m12_read_port=read_adapter,
            handover_port=saver, verified_caller_principal_id="M07", m12_context=context)
        outputs.append((output, saver))
    return tuple(outputs)


__all__ = ["BoundM07MarketFactsPort", "M12M07ReadAdapter", "M12M07SaveAdapter",
           "build_m07_request_for_candidate", "make_m07_context", "run_m07_for_candidates"]
