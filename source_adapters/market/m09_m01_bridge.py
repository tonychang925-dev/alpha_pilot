"""Read-only M01/M02/M12 upstream boundary bridges for M09 Contract v0.1.1.

Strictly consumes M01 public read-only port (PostgresM01Adapter) and pure
m01_facts helpers (compute_breadth, tushare_large_net). Zero direct SQL,
zero DB writes, zero modifications to M01-M05, zero fallback/mock/stub logic,
and honest fail-closed boundaries while M06/M07/M08/M10/M12 are unprovisioned
on baseline main.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Mapping

from core.contracts.m01 import (
    AvailabilityStatus,
    Diagnostic,
    Scope,
    indicator_availability,
)
from core.contracts.m02 import MarketEnvironmentComposite
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m09 import (
    ALLOWED_CALENDAR_EXCHANGES,
    EXTERNAL_REFERENCE_MODE,
    F10_RETIRED_STATUS,
    M09_AP_R7_NOT_LIVE_OR_BLOCKED,
    M09_CALENDAR_EXCHANGE_BLOCKED,
    M09_CALENDAR_READ_FAILED,
    M09_CALENDAR_UNKNOWN,
    M09_F10_SOURCE_RETIRED,
    M09_M01_DF07_BLOCKED,
    M09_OPEN_RULE_TBD,
    M09_UPSTREAM_UNPINNED_OR_MISMATCH,
    READ_SEMANTICS_PHASE1A,
    CalendarDayView,
    ComparisonDimensionEvidence,
    HistoricalE1SeriesReadResult,
    M01M09FactReadPort,
    M01MainlineFactsView,
    M02MarketEnvView,
    M03TechnicalEvidenceView,
    M10PreRoleFactsView,
    M12M09AssetReadPort,
    OptionalBeliefAssetView,
    PinnedE1ReadResult,
    PinnedLiveSnapshotReadResult,
)
from engines.market_state_engine.m01_facts import compute_breadth, tushare_large_net
from engines.theme_engine.m09_mainline_cycle import (
    format_decimal_ratio,
    normalize_decimal_str,
)
from source_adapters.market.m01_postgres import PostgresM01Adapter


def _map_m01_quality_to_artifact_status(quality: str) -> ArtifactStatus:
    if quality == "OK":
        return ArtifactStatus.COMPLETE
    if quality == "PARTIAL":
        return ArtifactStatus.PARTIAL
    if quality == "UNKNOWN":
        return ArtifactStatus.UNKNOWN
    if quality == "BLOCKED":
        return ArtifactStatus.BLOCKED
    return ArtifactStatus.FAILED


class M01PostgresM09FactBridge(M01M09FactReadPort):
    """Read-only bridge from PostgresM01Adapter + m01_facts to M09 M01M09FactReadPort.

    - Calendar: enforces Phase 1A SSE-only authorization; never defaults missing
      dates to open/closed.
    - Mainline facts: consumes read_equity_daily & read_moneyflow over verified
      deduplicated stock IDs, delegates breadth/big-loss to m01_facts.compute_breadth
      and Tushare large-order net flow to m01_facts.tushare_large_net.
    - Never proxies DF-07 real limit-up/limit-down with pct_chg; preserves F10
      as SOURCE_RETIRED without failing.
    """

    def __init__(self, m01_adapter: PostgresM01Adapter) -> None:
        self._m01 = m01_adapter

    def read_calendar(
        self,
        *,
        exchange: str,
        trade_date: date,
        window_start_date: date | None,
        purpose: str,
    ) -> CalendarDayView:
        if exchange not in ALLOWED_CALENDAR_EXCHANGES:
            return CalendarDayView(
                read_status=ArtifactStatus.BLOCKED,
                exchange=exchange,
                trade_date=trade_date,
                is_open=None,
                open_trading_dates_window=(),
                read_semantics=READ_SEMANTICS_PHASE1A,
                diagnostics=(
                    Diagnostic(
                        code=M09_CALENDAR_EXCHANGE_BLOCKED,
                        field="exchange",
                        key=(exchange, trade_date.isoformat()),
                        message=f"Exchange {exchange!r} is not authorized in Phase 1A (SSE only)",
                    ),
                ),
            )

        start = window_start_date if window_start_date is not None else trade_date
        if start > trade_date:
            return CalendarDayView(
                read_status=ArtifactStatus.BLOCKED,
                exchange=exchange,
                trade_date=trade_date,
                is_open=None,
                open_trading_dates_window=(),
                read_semantics=READ_SEMANTICS_PHASE1A,
                diagnostics=(
                    Diagnostic(
                        code=M09_CALENDAR_EXCHANGE_BLOCKED,
                        field="window_start_date",
                        key=(start.isoformat(), trade_date.isoformat()),
                        message="Calendar window_start_date is after trade_date",
                    ),
                ),
            )

        res = self._m01.read_calendar(
            exchange=exchange,
            start_date=start,
            end_date=trade_date,
            purpose=purpose,
        )
        if res.quality == AvailabilityStatus.FAILED.value:
            return CalendarDayView(
                read_status=ArtifactStatus.FAILED,
                exchange=exchange,
                trade_date=trade_date,
                is_open=None,
                open_trading_dates_window=(),
                read_semantics=res.read_semantics,
                diagnostics=(
                    *res.diagnostics,
                    Diagnostic(
                        code=M09_CALENDAR_READ_FAILED,
                        field="calendar",
                        key=(exchange, trade_date.isoformat()),
                        message="M01 read_calendar returned FAILED",
                    ),
                ),
            )
        if res.quality == AvailabilityStatus.BLOCKED.value:
            return CalendarDayView(
                read_status=ArtifactStatus.BLOCKED,
                exchange=exchange,
                trade_date=trade_date,
                is_open=None,
                open_trading_dates_window=(),
                read_semantics=res.read_semantics,
                diagnostics=res.diagnostics,
            )
        if res.quality != "OK":
            # Incomplete or unknown calendar window must fail-closed UNKNOWN (never default to open/closed)
            return CalendarDayView(
                read_status=ArtifactStatus.UNKNOWN,
                exchange=exchange,
                trade_date=trade_date,
                is_open=None,
                open_trading_dates_window=(),
                read_semantics=res.read_semantics,
                diagnostics=(
                    *res.diagnostics,
                    Diagnostic(
                        code=M09_CALENDAR_UNKNOWN,
                        field="calendar",
                        key=(exchange, trade_date.isoformat()),
                        message=f"M01 calendar quality={res.quality!r} is incomplete or unknown",
                    ),
                ),
            )

        target_row = next((r for r in res.rows if r.trade_date == trade_date), None)
        if target_row is None:
            return CalendarDayView(
                read_status=ArtifactStatus.UNKNOWN,
                exchange=exchange,
                trade_date=trade_date,
                is_open=None,
                open_trading_dates_window=(),
                read_semantics=res.read_semantics,
                diagnostics=(
                    *res.diagnostics,
                    Diagnostic(
                        code=M09_CALENDAR_UNKNOWN,
                        field="calendar",
                        key=(exchange, trade_date.isoformat()),
                        message="Target trade_date missing from M01 calendar result",
                    ),
                ),
            )

        open_dates = tuple(sorted(r.trade_date for r in res.rows if r.is_open))
        return CalendarDayView(
            read_status=ArtifactStatus.COMPLETE,
            exchange=exchange,
            trade_date=trade_date,
            is_open=target_row.is_open,
            open_trading_dates_window=open_dates,
            read_semantics=res.read_semantics,
            diagnostics=res.diagnostics,
        )

    def read_mainline_facts(
        self,
        *,
        trade_date: date,
        mainline_id: str,
        scope_version: str,
        dedup_member_stock_ids: tuple[str, ...],
        purpose: str,
    ) -> M01MainlineFactsView:
        dedup_ids = tuple(sorted(set(dedup_member_stock_ids)))
        scope = Scope.ids(*dedup_ids) if dedup_ids else Scope.empty()

        eq_res = self._m01.read_equity_daily(
            start_date=trade_date,
            end_date=trade_date,
            scope=scope,
            purpose=purpose,
        )
        mf_res = self._m01.read_moneyflow(
            start_date=trade_date,
            end_date=trade_date,
            scope=scope,
            purpose=purpose,
        )

        f10_avail = indicator_availability("FLOW.F10.NET")
        f10_status = (
            F10_RETIRED_STATUS
            if f10_avail.status is AvailabilityStatus.SOURCE_RETIRED
            else f10_avail.status.value
        )
        df07_avail = indicator_availability("BREADTH.LIMIT_DOWN_COUNT")
        df07_status = _map_m01_quality_to_artifact_status(df07_avail.status.value)
        if df07_avail.status is AvailabilityStatus.BLOCKED:
            df07_status = ArtifactStatus.BLOCKED

        traded_amt_avail = indicator_availability("FLOW.TRADED_AMOUNT")

        diags: list[Diagnostic] = [
            *eq_res.diagnostics,
            *mf_res.diagnostics,
            Diagnostic(
                code=M09_F10_SOURCE_RETIRED,
                field="f10_source_status",
                key=(mainline_id, trade_date.isoformat()),
                message="M01 FLOW.F10.NET is SOURCE_RETIRED; preserved as disclosure without failing",
            ),
        ]
        if df07_status is ArtifactStatus.BLOCKED:
            diags.append(
                Diagnostic(
                    code=M09_M01_DF07_BLOCKED,
                    field="df07_limit_status",
                    key=(mainline_id, trade_date.isoformat()),
                    message=(
                        f"M01 DF-07 real limit facts are BLOCKED ({df07_avail.reason}); "
                        "pct_chg proxy strictly forbidden"
                    ),
                )
            )

        # Propagate read failure or permission block honestly
        if (
            eq_res.quality == AvailabilityStatus.FAILED.value
            or mf_res.quality == AvailabilityStatus.FAILED.value
        ):
            return M01MainlineFactsView(
                read_status=ArtifactStatus.FAILED,
                trade_date=trade_date,
                read_semantics=READ_SEMANTICS_PHASE1A,
                breadth_status=ArtifactStatus.FAILED,
                member_count=len(dedup_ids),
                adv_count=None,
                dec_count=None,
                flat_count=None,
                big_loss_count=None,
                tushare_large_net_yuan=None,
                f10_source_status=f10_status,
                df07_limit_status=df07_status,
                diagnostics=tuple(diags),
            )
        if (
            eq_res.quality == AvailabilityStatus.BLOCKED.value
            or mf_res.quality == AvailabilityStatus.BLOCKED.value
        ):
            return M01MainlineFactsView(
                read_status=ArtifactStatus.BLOCKED,
                trade_date=trade_date,
                read_semantics=READ_SEMANTICS_PHASE1A,
                breadth_status=ArtifactStatus.BLOCKED,
                member_count=len(dedup_ids),
                adv_count=None,
                dec_count=None,
                flat_count=None,
                big_loss_count=None,
                tushare_large_net_yuan=None,
                f10_source_status=f10_status,
                df07_limit_status=df07_status,
                diagnostics=tuple(diags),
            )

        # Delegate breadth & -5% big-loss calculation strictly to M01 pure helper
        pct_rows = tuple((row.stock_id, row.pct_chg) for row in eq_res.rows)
        breadth = compute_breadth(
            pct_rows,
            legal_scope_members=dedup_ids,
            scope_complete=True,
        )
        breadth_status = _map_m01_quality_to_artifact_status(breadth.quality)

        # Delegate Tushare large-order net flow per member to M01 pure helper (never zero-fill missing)
        tushare_total: Decimal | None = None
        mf_by_id = {row.stock_id: row for row in mf_res.rows}
        if dedup_ids and all(sid in mf_by_id for sid in dedup_ids):
            running = Decimal("0")
            all_ok = True
            for sid in dedup_ids:
                mf_row = mf_by_id[sid]
                nf = tushare_large_net(
                    mf_row.buy_elg_yuan,
                    mf_row.buy_lg_yuan,
                    mf_row.sell_elg_yuan,
                    mf_row.sell_lg_yuan,
                )
                if nf.quality != "OK" or nf.value is None:
                    all_ok = False
                    break
                running += nf.value
            if all_ok:
                tushare_total = running

        tushare_str = (
            normalize_decimal_str(format(tushare_total, "f"))
            if tushare_total is not None
            else None
        )

        # Build primacy comparison facts honestly per Phase 1A supply reality
        turnover_dim = ComparisonDimensionEvidence(
            status=(
                ArtifactStatus.BLOCKED
                if traded_amt_avail.status is AvailabilityStatus.BLOCKED
                else ArtifactStatus.NOT_EVALUABLE
            ),
            evidence_ref=None,
            basis_id=None,
            value_str=None,
            reason_codes=(M09_OPEN_RULE_TBD,),
        )
        inflow_dim = ComparisonDimensionEvidence(
            status=ArtifactStatus.NOT_EVALUABLE,
            evidence_ref=None,
            basis_id=None,
            value_str=None,
            reason_codes=(M09_OPEN_RULE_TBD,),
        )
        breadth_ref = f"m01:breadth:{trade_date:%Y%m%d}:{mainline_id}"
        if (
            breadth_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
            and breadth.known_count > 0
        ):
            upward_breadth_dim = ComparisonDimensionEvidence(
                status=breadth_status,
                evidence_ref=breadth_ref,
                basis_id="M01_BREADTH_ADV_DEC_FLAT_V1",
                value_str=format_decimal_ratio(
                    breadth.advance_count, breadth.known_count
                ),
                reason_codes=(),
            )
        else:
            upward_breadth_dim = ComparisonDimensionEvidence(
                status=breadth_status,
                evidence_ref=None,
                basis_id=None,
                value_str=None,
                reason_codes=(),
            )

        inst_refs: tuple[str, ...] = (
            (f"m01:flow:tushare:{trade_date:%Y%m%d}:{mainline_id}",)
            if tushare_str is not None
            else ()
        )

        eq_status = _map_m01_quality_to_artifact_status(eq_res.quality)
        mf_status = _map_m01_quality_to_artifact_status(mf_res.quality)
        if eq_status is ArtifactStatus.UNKNOWN:
            overall_read_status = ArtifactStatus.UNKNOWN
        elif eq_status is ArtifactStatus.PARTIAL or mf_status is not ArtifactStatus.COMPLETE:
            overall_read_status = ArtifactStatus.PARTIAL
        else:
            overall_read_status = ArtifactStatus.COMPLETE

        return M01MainlineFactsView(
            read_status=overall_read_status,
            trade_date=trade_date,
            read_semantics=READ_SEMANTICS_PHASE1A,
            breadth_status=breadth_status,
            member_count=len(dedup_ids),
            adv_count=breadth.advance_count if breadth.known_count > 0 else None,
            dec_count=breadth.decline_count if breadth.known_count > 0 else None,
            flat_count=breadth.flat_count if breadth.known_count > 0 else None,
            big_loss_count=breadth.big_loss_count if breadth.known_count > 0 else None,
            tushare_large_net_yuan=tushare_str,
            f10_source_status=f10_status,
            df07_limit_status=df07_status,
            known_limit_denom=None,
            unknown_or_na_limit_count=None,
            limit_up_count=None,
            limit_down_count=None,
            big_loss_known_denom=breadth.known_count if breadth.known_count > 0 else None,
            big_loss_unknown_or_na_count=breadth.unknown_count,
            big_loss_threshold_basis_id=None,  # OPEN-M09-03: mainline -5% basis unfrozen
            big_loss_denom_basis_id=None,      # OPEN-M09-03: mainline denom basis unfrozen
            turnover_activity_density=turnover_dim,
            capital_inflow_continuity=inflow_dim,
            upward_breadth_evidence=upward_breadth_dim,
            high_amount_members_perf_ref=None,
            broad_member_decline_ref=breadth_ref if breadth.known_count > 0 else None,
            relay_and_breadth_deterioration_refs=(breadth_ref,) if breadth.known_count > 0 else (),
            institutional_evidence_refs=inst_refs,
            speculative_evidence_refs=(),
            diagnostics=tuple(diags),
        )


def project_m02_composite_to_m09_view(
    composite: MarketEnvironmentComposite,
    *,
    pinned_version_ref: str | None,
    save_status: SaveStatus,
    publish_eligibility: PublishEligibility,
) -> M02MarketEnvView:
    """Pure read-only projection from a real M02 MarketEnvironmentComposite to M02MarketEnvView.

    Never fabricates save_status=SAVED or frozen benchmark basis IDs.
    """

    art_status = ArtifactStatus(composite.composite_status.value)
    e05 = composite.e05
    known_denom = e05.known_count if e05.known_count > 0 else None
    cov_ratio = (
        format_decimal_ratio(e05.known_count, e05.total_count)
        if e05.total_count > 0
        else None
    )
    e05_status = ArtifactStatus(e05.status.value)
    summary_ref = (
        f"{pinned_version_ref}:summary" if pinned_version_ref is not None else None
    )
    big_loss_ref = (
        f"{pinned_version_ref}:e05" if pinned_version_ref is not None else None
    )
    src_semantics = {src.read_semantics for src in composite.provenance.input_sources}
    if composite.provenance.strict_pit:
        m02_read_semantics = "STRICT_PIT"
    elif src_semantics == {READ_SEMANTICS_PHASE1A}:
        m02_read_semantics = READ_SEMANTICS_PHASE1A
    else:
        m02_read_semantics = "UNKNOWN"

    return M02MarketEnvView(
        read_status=ArtifactStatus.COMPLETE,
        pinned_version_ref=pinned_version_ref,
        save_status=save_status,
        publish_eligibility=publish_eligibility,
        artifact_status=art_status,
        trade_date=composite.trade_date,
        cutoff_at=composite.cutoff_at,
        read_semantics=m02_read_semantics,
        summary_ref=summary_ref,
        market_big_loss_ref=big_loss_ref,
        market_big_loss_count=e05.big_loss_count if known_denom is not None else None,
        market_big_loss_known_denom=known_denom,
        market_big_loss_coverage_ratio=cov_ratio,
        market_big_loss_threshold_basis_id=None,  # OPEN-M09-03 alignment pending
        market_big_loss_denom_basis_id=None,      # OPEN-M09-03 alignment pending
        relative_benchmark_status=e05_status,
        market_belief_context_ref=pinned_version_ref,
        external_reference_mode=EXTERNAL_REFERENCE_MODE,
        diagnostics=tuple(composite.diagnostics),
    )


class M12M09UnprovisionedAssetReadPort(M12M09AssetReadPort):
    """Honest fail-closed M12 read-only boundary while M12 RS-05 / M06 / M07 / M08 / M10 are unmerged.

    Optional pre-populated real pinned M02 projections (e.g. produced by real M02 on
    the baseline DB) may be passed via pinned_m02_views for honest boundary testing,
    without ever fabricating SAVED status or fake Live/M03/M06/M07/M10/E1 assets.
    """

    def __init__(
        self,
        *,
        pinned_m02_views: Mapping[str, M02MarketEnvView] | None = None,
    ) -> None:
        self._pinned_m02_views: dict[str, M02MarketEnvView] = dict(
            pinned_m02_views or {}
        )

    def read_pinned_live_snapshot(
        self,
        *,
        live_snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedLiveSnapshotReadResult:
        return PinnedLiveSnapshotReadResult(
            read_status=ArtifactStatus.BLOCKED,
            live_snapshot_version=None,
            trade_date=trade_date,
            cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            live_entries=(),
            diagnostics=(
                Diagnostic(
                    code=M09_AP_R7_NOT_LIVE_OR_BLOCKED,
                    field="live_snapshot",
                    key=(live_snapshot_version, trade_date.isoformat()),
                    message=(
                        "M12 RS-05 pinned Live/Scope snapshot port is not yet merged/provisioned "
                        "on baseline main (fail-closed BLOCKED)"
                    ),
                ),
            ),
        )

    def read_pinned_m02_market_env(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> M02MarketEnvView:
        if pinned_version_ref in self._pinned_m02_views:
            return self._pinned_m02_views[pinned_version_ref]
        return M02MarketEnvView(
            read_status=ArtifactStatus.BLOCKED,
            pinned_version_ref=None,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            artifact_status=ArtifactStatus.BLOCKED,
            trade_date=None,
            cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            diagnostics=(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="m02_pinned_version_ref",
                    key=(pinned_version_ref,),
                    message="M12 pinned M02 repository is not yet merged/provisioned (fail-closed BLOCKED)",
                ),
            ),
        )

    def read_pinned_m03_technical(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> M03TechnicalEvidenceView:
        return M03TechnicalEvidenceView(
            read_status=ArtifactStatus.BLOCKED,
            pinned_version_ref=None,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            artifact_status=ArtifactStatus.BLOCKED,
            mainline_id=None,
            scope_version=None,
            trade_date=None,
            cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            df06b_series_available=False,
            rc03_3_4_frozen=False,
            diagnostics=(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="m03_pinned_version_ref",
                    key=(pinned_version_ref,),
                    message="M12 pinned M03 RC-03.3/03.4 & DF-06b mainline series are not yet provisioned (fail-closed BLOCKED)",
                ),
            ),
        )

    def read_pinned_m10_pre_role(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> M10PreRoleFactsView:
        return M10PreRoleFactsView(
            read_status=ArtifactStatus.BLOCKED,
            pinned_version_ref=None,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            artifact_status=ArtifactStatus.BLOCKED,
            source_stage=None,
            mainline_id=None,
            scope_version=None,
            trade_date=None,
            cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            diagnostics=(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="m10_pre_pinned_version_ref",
                    key=(pinned_version_ref,),
                    message="M10 RC-08a pre-cycle role port is not yet merged/provisioned (fail-closed BLOCKED)",
                ),
            ),
        )

    def read_optional_pinned_belief_asset(
        self,
        *,
        source_module: str,
        pinned_version_ref: str,
        purpose: str,
    ) -> OptionalBeliefAssetView:
        return OptionalBeliefAssetView(
            read_status=ArtifactStatus.BLOCKED,
            source_module=source_module,
            pinned_version_ref=None,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            mainline_id=None,
            member_root_ids=(),
            trade_date=None,
            cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            diagnostics=(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field=f"{source_module.lower()}_pinned_version_ref",
                    key=(pinned_version_ref,),
                    message=f"{source_module} pinned belief repository is not yet merged/provisioned",
                ),
            ),
        )

    def read_pinned_e1_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedE1ReadResult:
        return PinnedE1ReadResult(
            read_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            result=None,
            diagnostics=(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="pinned_e1_version_refs",
                    key=(pinned_version_ref,),
                    message="M12 pinned E1 repository is not yet merged/provisioned (fail-closed BLOCKED)",
                ),
            ),
        )

    def read_historical_e1_series(
        self,
        *,
        mainline_id: str,
        window_start_date: date,
        window_end_date: date,
        pinned_e1_refs_by_date: tuple[tuple[date, str], ...] | None,
        purpose: str,
    ) -> HistoricalE1SeriesReadResult:
        return HistoricalE1SeriesReadResult(
            read_status=ArtifactStatus.BLOCKED,
            mainline_id=mainline_id,
            window_start_date=window_start_date,
            window_end_date=window_end_date,
            read_semantics=READ_SEMANTICS_PHASE1A,
            slices=(),
            diagnostics=(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="history_series",
                    key=(mainline_id, window_start_date.isoformat(), window_end_date.isoformat()),
                    message="M12 historical E1 series repository is not yet merged/provisioned (fail-closed BLOCKED)",
                ),
            ),
        )
