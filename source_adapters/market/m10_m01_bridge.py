"""Read-only M01/M03/M12 upstream boundary bridges for M10 Contract v0.1.1.

Zero direct SQL, zero modifications to M01/M03/M05, zero implicit ``latest`` queries,
zero pct_chg limit proxy, zero non-SSE M03 bypass, zero CSV anchor fallback,
and strict fail-closed semantics while M12 RS-05 and M09 E1 remain unprovisioned.
"""

from __future__ import annotations

from datetime import date, datetime

from core.contracts.m01 import Diagnostic, Scope, indicator_availability
from core.contracts.m03 import FieldStatus, M03ObjectRunOutput
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m10 import (
    F10_SOURCE_RETIRED_STATUS,
    M10_AP_R7_NOT_LIVE_OR_BLOCKED,
    M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH,
    M10_M03_BINDING_OR_UNPINNED_BLOCKED,
    M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
    READ_SEMANTICS_PHASE1A,
    CalendarDayView,
    M01ScopeRoleFactsReadResult,
    M01StockFactView,
    M03StockTechnicalView,
    M10M01FactReadPort,
    M10M12FormalHistoryReadPort,
    M10M12UpstreamArtifactReadPort,
    PinnedLiveSnapshotReadResult,
    PinnedM03ReadResult,
    PinnedM09E1ReadResult,
    PinnedPriorRoleSnapshotReadResult,
    PinnedRC08aReadResult,
)
from engines.market_state_engine.m01_facts import tushare_large_net
from engines.theme_engine.m10_role_research import normalize_decimal_str
from source_adapters.market.m01_postgres import PostgresM01Adapter


class M01PostgresM10FactBridge(M10M01FactReadPort):
    """Read-only projection bridge from PostgresM01Adapter to M10M01FactReadPort.

    - Consumes ONLY M01 public read ports (read_calendar, read_equity_daily,
      read_equity_basic, read_moneyflow) and pure m01_facts.tushare_large_net.
    - Preserves FLOW.F10.NET as SOURCE_RETIRED without failing or substituting Tushare.
    - Preserves DF-07 true limit/streak facts as BLOCKED (never approximates via pct_chg).
    - Never fills missing values (e.g. volume_ratio) with 0.
    """

    def __init__(self, m01_adapter: PostgresM01Adapter) -> None:
        self._m01 = m01_adapter

    def read_calendar(
        self,
        *,
        exchange: str,
        trade_date: date,
        purpose: str,
    ) -> CalendarDayView:
        res = self._m01.read_calendar(
            exchange=exchange,
            start_date=trade_date,
            end_date=trade_date,
            purpose=purpose,
        )
        if res.quality == "FAILED":
            return CalendarDayView(
                read_status=ArtifactStatus.FAILED,
                exchange=exchange,
                trade_date=trade_date,
                is_open=None,
                prev_trade_date=None,
                read_semantics=res.read_semantics,
                diagnostics=res.diagnostics,
            )
        if res.quality == "BLOCKED":
            return CalendarDayView(
                read_status=ArtifactStatus.BLOCKED,
                exchange=exchange,
                trade_date=trade_date,
                is_open=None,
                prev_trade_date=None,
                read_semantics=res.read_semantics,
                diagnostics=res.diagnostics,
            )
        if res.quality == "OK" and len(res.rows) == 1:
            row = res.rows[0]
            return CalendarDayView(
                read_status=ArtifactStatus.COMPLETE,
                exchange=row.exchange,
                trade_date=row.trade_date,
                is_open=row.is_open,
                prev_trade_date=row.prev_trade_date,
                read_semantics=res.read_semantics,
                diagnostics=res.diagnostics,
            )
        return CalendarDayView(
            read_status=ArtifactStatus.UNKNOWN,
            exchange=exchange,
            trade_date=trade_date,
            is_open=None,
            prev_trade_date=None,
            read_semantics=res.read_semantics,
            diagnostics=res.diagnostics,
        )

    def read_scope_stock_facts(
        self,
        *,
        trade_date: date,
        stock_ids: tuple[str, ...],
        purpose: str,
    ) -> M01ScopeRoleFactsReadResult:
        unique_ids = tuple(sorted(set(stock_ids)))
        if not unique_ids:
            return M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.COMPLETE,
                trade_date=trade_date,
                read_semantics=READ_SEMANTICS_PHASE1A,
                stock_facts=(),
                diagnostics=(),
            )

        scope = Scope.ids(*unique_ids)
        daily_res = self._m01.read_equity_daily(
            start_date=trade_date,
            end_date=trade_date,
            scope=scope,
            purpose=purpose,
            strict_pit=False,
        )
        if daily_res.quality == "FAILED":
            return M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.FAILED,
                trade_date=trade_date,
                read_semantics=daily_res.read_semantics,
                stock_facts=(),
                diagnostics=daily_res.diagnostics,
            )
        if daily_res.quality == "BLOCKED":
            return M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.BLOCKED,
                trade_date=trade_date,
                read_semantics=daily_res.read_semantics,
                stock_facts=(),
                diagnostics=daily_res.diagnostics,
            )

        basic_res = self._m01.read_equity_basic(
            start_date=trade_date,
            end_date=trade_date,
            scope=scope,
            purpose=purpose,
        )
        if basic_res.quality == "FAILED":
            return M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.FAILED,
                trade_date=trade_date,
                read_semantics=basic_res.read_semantics,
                stock_facts=(),
                diagnostics=basic_res.diagnostics,
            )
        if basic_res.quality == "BLOCKED":
            return M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.BLOCKED,
                trade_date=trade_date,
                read_semantics=basic_res.read_semantics,
                stock_facts=(),
                diagnostics=basic_res.diagnostics,
            )

        flow_res = self._m01.read_moneyflow(
            start_date=trade_date,
            end_date=trade_date,
            scope=scope,
            purpose=purpose,
        )
        if flow_res.quality == "FAILED":
            return M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.FAILED,
                trade_date=trade_date,
                read_semantics=flow_res.read_semantics,
                stock_facts=(),
                diagnostics=flow_res.diagnostics,
            )
        if flow_res.quality == "BLOCKED":
            return M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.BLOCKED,
                trade_date=trade_date,
                read_semantics=flow_res.read_semantics,
                stock_facts=(),
                diagnostics=flow_res.diagnostics,
            )

        daily_by_id = {r.stock_id: r for r in daily_res.rows if r.trade_date == trade_date}
        basic_by_id = {r.stock_id: r for r in basic_res.rows if r.trade_date == trade_date}
        flow_by_id = {r.stock_id: r for r in flow_res.rows if r.trade_date == trade_date}

        f10_avail = indicator_availability("FLOW.F10.NET")
        f10_status = f10_avail.status.value if f10_avail.status.value == F10_SOURCE_RETIRED_STATUS else F10_SOURCE_RETIRED_STATUS
        limit_avail = indicator_availability("EQ.LIMIT_UP")
        streak_avail = indicator_availability("EQ.STREAK")
        df07_status = (
            ArtifactStatus.BLOCKED
            if limit_avail.status.value == "BLOCKED" or streak_avail.status.value == "BLOCKED"
            else ArtifactStatus.UNKNOWN
        )

        views: list[M01StockFactView] = []
        any_missing = False
        any_partial = False

        for sid in unique_ids:
            d_row = daily_by_id.get(sid)
            if d_row is None:
                any_missing = True
                continue
            b_row = basic_by_id.get(sid)
            f_row = flow_by_id.get(sid)

            large_net_str: str | None = None
            if f_row is not None:
                net_fact = tushare_large_net(
                    f_row.buy_elg_yuan,
                    f_row.buy_lg_yuan,
                    f_row.sell_elg_yuan,
                    f_row.sell_lg_yuan,
                )
                if net_fact.quality == "OK" and net_fact.value is not None:
                    large_net_str = normalize_decimal_str(net_fact.value)

            close_str = normalize_decimal_str(d_row.close)
            pct_str = normalize_decimal_str(d_row.pct_chg)
            amt_str = normalize_decimal_str(d_row.amount_yuan)
            tr_str = normalize_decimal_str(b_row.turnover_rate_pct) if b_row is not None else None
            trf_str = normalize_decimal_str(b_row.turnover_rate_f_pct) if b_row is not None else None
            vr_str = normalize_decimal_str(b_row.volume_ratio) if b_row is not None else None

            if close_str is None or pct_str is None or amt_str is None:
                st = ArtifactStatus.UNKNOWN
                any_missing = True
            elif tr_str is None or trf_str is None or vr_str is None or large_net_str is None:
                st = ArtifactStatus.PARTIAL
                any_partial = True
            else:
                st = ArtifactStatus.COMPLETE

            views.append(
                M01StockFactView(
                    stock_id=sid,
                    m01_fact_status=st,
                    close_price=close_str,
                    pct_chg=pct_str,
                    amount_yuan=amt_str,
                    turnover_rate_pct=tr_str,
                    turnover_rate_f_pct=trf_str,
                    volume_ratio=vr_str,
                    tushare_large_net_yuan=large_net_str,
                    f10_source_status=f10_status,
                    df07_limit_status=df07_status,
                    is_limit_up=None,
                    is_limit_down=None,
                    streak_count=None,
                    prior_round_peak_streak=None,
                    peak_window_rule_ref=None,
                    diagnostics=(),
                )
            )

        if any_missing:
            overall = ArtifactStatus.UNKNOWN
        elif any_partial:
            overall = ArtifactStatus.PARTIAL
        else:
            overall = ArtifactStatus.COMPLETE

        return M01ScopeRoleFactsReadResult(
            read_status=overall,
            trade_date=trade_date,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stock_facts=tuple(views),
            diagnostics=(*daily_res.diagnostics, *basic_res.diagnostics, *flow_res.diagnostics),
        )


def project_m03_output_to_m10_view(
    m03_output: M03ObjectRunOutput,
    *,
    pinned_version_ref: str | None,
    save_status: SaveStatus,
    fallback_trade_date: date | None = None,
    fallback_cutoff_at: datetime | None = None,
) -> M03StockTechnicalView:
    """Thin projection from real M03ObjectRunOutput to M10 M03StockTechnicalView.

    Strictly preserves M03 OPEN #9 Option A non-SSE BLOCKED_SOURCE_PERMISSION isolation,
    rc5_below_ma10 factual-only status, and RC-03.3/03.4 DEFERRED -> NOT_EVALUABLE.
    """

    if m03_output.result is not None:
        res = m03_output.result
        rc5_metric = res.rc03_1.factual_metrics.rc5_below_ma10
        rc5_val = rc5_metric.value if rc5_metric.status is FieldStatus.VALID else None
        is_non_sse_blocked = (
            res.composite_status.value == "BLOCKED"
            and (
                res.exchange != "SSE"
                or any("BLOCKED_SOURCE_PERMISSION" in d.code for d in res.diagnostics)
            )
        )
        return M03StockTechnicalView(
            pinned_version_ref=pinned_version_ref,
            save_status=save_status,
            publish_eligibility=PublishEligibility(res.publish_eligibility.value),
            artifact_status=ArtifactStatus(res.composite_status.value),
            stock_id=res.object_id,
            exchange=res.exchange,
            trade_date=res.analysis_date,
            cutoff_at=res.cutoff_at,
            read_semantics=res.provenance.read_semantics,
            rc03_1_status=ArtifactStatus(res.rc03_1.status.value),
            rc03_2_status=ArtifactStatus(res.rc03_2.status.value),
            rc5_below_ma10=rc5_val,
            deferred_rc03_3_4_status=ArtifactStatus.NOT_EVALUABLE,
            blocked_source_permission=is_non_sse_blocked,
            diagnostics=res.diagnostics,
        )

    audit = m03_output.audit_record
    assert audit is not None
    is_non_sse_blocked = (
        audit.composite_status.value == "BLOCKED"
        and (
            (audit.exchange is not None and audit.exchange != "SSE")
            or "BLOCKED_SOURCE_PERMISSION" in audit.failure_code
            or any("BLOCKED_SOURCE_PERMISSION" in d.code for d in audit.diagnostics)
        )
    )
    td = audit.analysis_date or fallback_trade_date
    if td is None or fallback_cutoff_at is None:
        raise ValueError("fallback_trade_date and fallback_cutoff_at required when projecting audit_record")
    return M03StockTechnicalView(
        pinned_version_ref=pinned_version_ref,
        save_status=save_status,
        publish_eligibility=PublishEligibility(audit.publish_eligibility.value),
        artifact_status=ArtifactStatus(audit.composite_status.value),
        stock_id=audit.object_id or m03_output.object_id,
        exchange=audit.exchange or "UNKNOWN",
        trade_date=td,
        cutoff_at=fallback_cutoff_at,
        read_semantics=READ_SEMANTICS_PHASE1A,
        rc03_1_status=ArtifactStatus(audit.composite_status.value),
        rc03_2_status=ArtifactStatus(audit.composite_status.value),
        rc5_below_ma10=None,
        deferred_rc03_3_4_status=ArtifactStatus.NOT_EVALUABLE,
        blocked_source_permission=is_non_sse_blocked,
        diagnostics=audit.diagnostics,
    )


class M12FormalHistoryUnavailablePort(M10M12FormalHistoryReadPort):
    """Fail-closed M12 RS-05 read boundary while M12 is unprovisioned in main (OPEN-M10-08).

    Never reads legacy CSV anchors, old reports, or unconfirmed nominations.
    """

    def read_pinned_live_snapshot(
        self,
        *,
        live_snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedLiveSnapshotReadResult:
        return PinnedLiveSnapshotReadResult(
            read_status=ArtifactStatus.BLOCKED,
            live_snapshot_version=live_snapshot_version,
            trade_date=trade_date,
            cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            live_entries=(),
            diagnostics=(
                Diagnostic(
                    code=M10_AP_R7_NOT_LIVE_OR_BLOCKED,
                    field="m12_rs05_live_snapshot",
                    key=(live_snapshot_version, trade_date.isoformat(), purpose),
                    message=(
                        "M12 RS-05 pinned Live/Scope snapshot read port is not yet provisioned "
                        "in baseline main (OPEN-M10-08); fail-closed BLOCKED with zero CSV fallback."
                    ),
                ),
            ),
        )

    def read_pinned_prior_role_snapshot(
        self,
        *,
        role_snapshot_version: str,
        mainline_id: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedPriorRoleSnapshotReadResult:
        return PinnedPriorRoleSnapshotReadResult(
            read_status=ArtifactStatus.BLOCKED,
            role_snapshot_version=role_snapshot_version,
            mainline_id=mainline_id,
            trade_date=trade_date,
            cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis=None,
            contains_same_day_t_cmd_changes=None,
            leader_anchor_state=None,
            prior_formal_leaders=(),
            zhongjun_anchor_state=None,
            prior_formal_zhongjuns=(),
            candidate_channel_status=None,
            unconfirmed_candidates=(),
            diagnostics=(
                Diagnostic(
                    code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                    field="m12_rs05_prior_role_snapshot",
                    key=(role_snapshot_version, mainline_id, trade_date.isoformat()),
                    message=(
                        "M12 RS-05 pinned T-1 prior role snapshot read port is not yet provisioned "
                        "in baseline main (OPEN-M10-08); fail-closed BLOCKED with zero CSV/NOMINATED fallback."
                    ),
                ),
            ),
        )


class M12UpstreamArtifactUnavailablePort(M10M12UpstreamArtifactReadPort):
    """Fail-closed M12 pinned artifact read boundary while M09/M12 are unprovisioned in main."""

    def read_pinned_m03_stock_result(
        self,
        *,
        pinned_version_ref: str,
        stock_id: str,
        purpose: str,
    ) -> PinnedM03ReadResult:
        return PinnedM03ReadResult(
            read_status=ArtifactStatus.BLOCKED,
            result=None,
            diagnostics=(
                Diagnostic(
                    code=M10_M03_BINDING_OR_UNPINNED_BLOCKED,
                    field="m12_pinned_m03",
                    key=(pinned_version_ref, stock_id, purpose),
                    message="M12 pinned M03 artifact store is not yet provisioned in baseline main; fail-closed BLOCKED.",
                ),
            ),
        )

    def read_pinned_rc08a_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedRC08aReadResult:
        return PinnedRC08aReadResult(
            read_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            result=None,
            diagnostics=(
                Diagnostic(
                    code=M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="m12_pinned_rc08a",
                    key=(pinned_version_ref, purpose),
                    message="M12 pinned RC-08a artifact store is not yet provisioned in baseline main; fail-closed BLOCKED.",
                ),
            ),
        )

    def read_pinned_m09_e1_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM09E1ReadResult:
        return PinnedM09E1ReadResult(
            read_status=ArtifactStatus.BLOCKED,
            result=None,
            diagnostics=(
                Diagnostic(
                    code=M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="m12_pinned_m09_e1",
                    key=(pinned_version_ref, purpose),
                    message="M12 pinned M09 E1 artifact store is not yet provisioned in baseline main (OPEN-M10-06/08); fail-closed BLOCKED.",
                ),
            ),
        )
