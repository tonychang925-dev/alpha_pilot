"""Read-only M01 PostgreSQL & M04/M12 upstream boundary bridges for M07 Contract v0.1.

Zero direct SQL, zero modifications to M01/M02/M03/M04/M05, zero index B-class reads,
zero Jiuyan raw[35] reads, zero pct_chg limit-up fabrication, zero self-summed
FLOW.TRADED_AMOUNT, and strict fail-closed semantics on unprovisioned upstream ports.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Sequence

from core.contracts.m01 import Diagnostic, ReadResult, Scope, indicator_availability
from core.contracts.m07 import (
    READ_SEMANTICS_PHASE1A,
    ArtifactStatus,
    CalendarRow,
    EquityBasicRow,
    EquityDailyRow,
    FieldStatus,
    HistoricalM07SliceView,
    LiveExistingScopeSnapshotView,
    LiveScopeReadStatus,
    M01BreadthFactView,
    M01LimitUpEchelonFactView,
    M01RangeFlowFactView,
    M07M01ReadPort,
    M07M12ReadPort,
    MoneyFlowRow,
    PinnedM03ResultView,
    PinnedM04OfficialScopeView,
    PinnedM05CandidateSetView,
    SaveStatus,
    ThemeMemberRow,
)
from engines.market_state_engine.m01_facts import compute_breadth, tushare_large_net
from source_adapters.market.m01_postgres import PostgresM01Adapter


class M01PostgresM07Bridge(M07M01ReadPort):
    """Thin read-only projection adapter wrapping PostgresM01Adapter + m01_facts for M07.

    Strictly delegates breadth to ``m01_facts.compute_breadth`` and Tushare large-order
    net flow to ``m01_facts.tushare_large_net``. M01 B/C indicators (limit-up/streak/
    big-bull/range traded amount/rank) fail closed with BLOCKED per M01 v0.3 registry.
    """

    def __init__(self, m01_adapter: PostgresM01Adapter) -> None:
        self._m01 = m01_adapter

    def read_calendar(
        self,
        *,
        exchange: str,
        start_date: date,
        end_date: date,
        purpose: str,
    ) -> ReadResult[CalendarRow]:
        return self._m01.read_calendar(
            exchange=exchange,
            start_date=start_date,
            end_date=end_date,
            purpose=purpose,
        )

    def read_theme_members(
        self,
        *,
        trade_date: date,
        subject_ids: Sequence[str],
        purpose: str,
    ) -> ReadResult[ThemeMemberRow]:
        return self._m01.read_theme_members(
            trade_date=trade_date,
            subject_ids=subject_ids,
            purpose=purpose,
        )

    def read_equity_daily(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
        strict_pit: bool = False,
    ) -> ReadResult[EquityDailyRow]:
        return self._m01.read_equity_daily(
            start_date=start_date,
            end_date=end_date,
            scope=scope,
            purpose=purpose,
            strict_pit=strict_pit,
        )

    def read_equity_basic(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[EquityBasicRow]:
        return self._m01.read_equity_basic(
            start_date=start_date,
            end_date=end_date,
            scope=scope,
            purpose=purpose,
        )

    def read_moneyflow(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[MoneyFlowRow]:
        return self._m01.read_moneyflow(
            start_date=start_date,
            end_date=end_date,
            scope=scope,
            purpose=purpose,
        )

    def compute_scope_breadth(
        self,
        *,
        trade_date: date,
        dedup_stock_ids: Sequence[str],
        equity_rows: Sequence[EquityDailyRow],
    ) -> M01BreadthFactView:
        bf = compute_breadth(
            tuple((r.stock_id, r.pct_chg) for r in equity_rows if r.trade_date == trade_date),
            legal_scope_members=dedup_stock_ids,
            scope_complete=True,
        )
        if bf.quality == "OK":
            status = ArtifactStatus.COMPLETE
        elif bf.quality == "PARTIAL":
            status = ArtifactStatus.PARTIAL
        else:
            status = ArtifactStatus.UNKNOWN
        return M01BreadthFactView(
            status=status,
            adv_count=bf.advance_count,
            dec_count=bf.decline_count,
            flat_count=bf.flat_count,
            known_denom=bf.known_count,
            unknown_count=bf.unknown_count,
            total_count=bf.total_count,
            adv_ratio=bf.advance_ratio,
            big_loss_count=bf.big_loss_count,
            diagnostics=tuple(Diagnostic(code=d, message=d) for d in bf.diagnostics),
        )

    def compute_tushare_large_net(
        self,
        *,
        row: MoneyFlowRow,
    ) -> tuple[Decimal | None, FieldStatus, str | None]:
        nf = tushare_large_net(
            row.buy_elg_yuan,
            row.buy_lg_yuan,
            row.sell_elg_yuan,
            row.sell_lg_yuan,
        )
        if nf.quality == "OK" and nf.value is not None:
            return (nf.value, FieldStatus.VALID, None)
        return (None, FieldStatus.UNKNOWN, nf.reason)

    def read_limit_up_and_big_bull_facts(
        self,
        *,
        trade_date: date,
        scope: Scope,
        purpose: str,
    ) -> M01LimitUpEchelonFactView:
        """旧兼容面：阶段2正向不可达（K1 由同一 DF-07 快照派生），明文 BLOCKED。"""

        lim_avail = indicator_availability("EQ.LIMIT_UP")
        bb_avail = indicator_availability("EQ.BIG_BULL_AMPLITUDE")
        return M01LimitUpEchelonFactView(
            status=ArtifactStatus.BLOCKED,
            limit_up_count=None,
            streak_count=None,
            max_streak=None,
            echelon_distribution=(),
            known_limit_denom=None,
            big_bull_count=None,
            big_bull_known_denom=None,
            diagnostics=(
                Diagnostic(
                    code="M07_UPSTREAM_M01_BC_UNAVAILABLE",
                    field="k1_limit_up_echelon",
                    key=(trade_date.isoformat(),),
                    message=(
                        f"M01 B/C limit-up & big-bull facts BLOCKED "
                        f"(EQ.LIMIT_UP={lim_avail.status.value}/{lim_avail.reason}, "
                        f"EQ.BIG_BULL_AMPLITUDE={bb_avail.status.value}/{bb_avail.reason})"
                    ),
                ),
            ),
        )

    def read_df07_limit_facts(self, *, trade_date: date, purpose: str):
        """DF-07 逐股事实（子任务A M01 口，spec-m07 §3.4 签名）。"""
        return self._m01.read_df07_limit_facts(trade_date=trade_date, purpose=purpose)

    def read_ths_hot_reasons(self, *, trade_date: date, stock_codes: Sequence[str], purpose: str):
        return self._m01.read_ths_hot_reasons(
            trade_date=trade_date, stock_codes=stock_codes, purpose=purpose)

    def read_jiuyan_batch(self, *, trade_date: date, batch_id: str | None, purpose: str):
        return self._m01.read_jiuyan_batch(trade_date=trade_date, batch_id=batch_id, purpose=purpose)

    def read_range_flow_and_rank_facts(
        self,
        *,
        trade_date: date,
        scope: Scope,
        scope_version: str,
        purpose: str,
    ) -> M01RangeFlowFactView:
        """M01 B DF-08 read port: fails closed with BLOCKED; never self-sums stock amounts."""

        amt_avail = indicator_availability("FLOW.TRADED_AMOUNT")
        rank_avail = indicator_availability("FLOW.RANK")
        return M01RangeFlowFactView(
            traded_amount_status=FieldStatus.BLOCKED,
            traded_amount_yuan=None,
            rank_status=FieldStatus.BLOCKED,
            rank_value=None,
            diagnostics=(
                Diagnostic(
                    code="M07_UPSTREAM_M01_BC_UNAVAILABLE",
                    field="k5_trading_activity",
                    key=(trade_date.isoformat(), scope_version),
                    message=(
                        f"M01 B range flow & rank facts BLOCKED "
                        f"(FLOW.TRADED_AMOUNT={amt_avail.status.value}/{amt_avail.reason}, "
                        f"FLOW.RANK={rank_avail.status.value}/{rank_avail.reason})"
                    ),
                ),
            ),
        )


# 阶段2：自报 SAVED 的 M04 直跑投影已删除（不留 fallback）；正向只走真 M12 pinned 适配。


class M12ReadUnavailableM07Port(M07M12ReadPort):
    """仅 Live/workshop/M03/历史 fail-closed 面；阶段2正向 M05/M04 不得走它（见 runtime.e2e_stage2_m07）。"""

    def read_pinned_m05_candidate_set(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM05CandidateSetView:
        return PinnedM05CandidateSetView(
            read_status=ArtifactStatus.BLOCKED,
            save_status=None,
            pinned_version_ref=None,
            candidate_set=None,
            diagnostics=(
                Diagnostic(
                    code="M07_M05_SET_ADMISSION_DENIED",
                    field="m12_read_port",
                    key=(pinned_version_ref,),
                    message="M12 pinned asset read store is not yet provisioned (fail-closed BLOCKED)",
                ),
            ),
        )

    def read_pinned_m04_official_root_scope(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM04OfficialScopeView:
        return PinnedM04OfficialScopeView(
            read_status=ArtifactStatus.BLOCKED,
            save_status=None,
            pinned_version_ref=None,
            trade_date=None,
            cutoff_at=None,
            read_semantics=None,
            artifact_kind="OFFICIAL_ROOT_FUNDING_SCOPE",
            artifact_status=ArtifactStatus.BLOCKED,
            diagnostics=(
                Diagnostic(
                    code="M07_SCOPE_UNRESOLVED",
                    field="m12_read_port",
                    key=(pinned_version_ref,),
                    message="M12 pinned M04 OfficialRootFundingScope read store is not yet provisioned",
                ),
            ),
        )

    def read_pinned_m03_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM03ResultView:
        return PinnedM03ResultView(
            read_status=ArtifactStatus.BLOCKED,
            save_status=None,
            pinned_version_ref=None,
            analysis_date=None,
            cutoff_at=None,
            read_semantics=None,
            object_id=None,
            object_type=None,
            exchange=None,
            composite_status=ArtifactStatus.BLOCKED,
        )

    def read_live_existing_scope_snapshot(
        self,
        *,
        snapshot_version: str,
        trade_date: date,
        mainline_id: str,
        purpose: str,
    ) -> LiveExistingScopeSnapshotView:
        return LiveExistingScopeSnapshotView(
            read_status=LiveScopeReadStatus.BLOCKED,
            echoed_snapshot_version=None,
            trade_date=trade_date,
            cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            mainline_id=mainline_id,
            scope_version=None,
            scope_granularity=None,
            representative_root_id=None,
            diagnostics=(
                Diagnostic(
                    code="M07_LIVE_SCOPE_ADMISSION_DENIED",
                    field="m12_read_port",
                    key=(snapshot_version, mainline_id),
                    message="M12 RS-05 LIVE_SCOPE store is not yet provisioned (fail-closed BLOCKED)",
                ),
            ),
        )

    def read_pinned_historical_m07_slice(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> HistoricalM07SliceView:
        return HistoricalM07SliceView(
            read_status=ArtifactStatus.BLOCKED,
            save_status=None,
            pinned_version_ref=None,
            trade_date=None,
            scope_id=None,
            scope_version=None,
            read_semantics=None,
        )


__all__ = [
    "M01PostgresM07Bridge",
    "M12ReadUnavailableM07Port",
]
