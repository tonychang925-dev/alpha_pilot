"""Read-only M01 Postgres to M04 read-port bridge (zero direct SQL, zero M01 modifications).

Delegates exclusively to ``PostgresM01Adapter`` public read methods and projects
M01 v0.3 rows to M04 Contract v0.1 immutable DTOs.

Because M01 main 19dea10 does not expose an authorized JYHF matched-event port
(OPEN-M04-01), ``read_jyhf_matched_events`` always returns BLOCKED with
``M04_JYHF_EVENT_PORT_UNAVAILABLE`` and never substitutes ``read_jyhf_raw`` or
``read_raw_news``.
"""

from __future__ import annotations

from datetime import date
from typing import Sequence

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from core.contracts.m04 import (
    JiuyanBatchRow,
    JiuyanRawGroupRow,
    JiuyanRawMemberRow,
    JyhfMatchedEventRow,
    M04M01ReadPort,
    ThemeDirectoryRow,
    ThemeMemberRow,
)
from source_adapters.market.m01_postgres import PostgresM01Adapter


class M01PostgresM04Bridge(M04M01ReadPort):
    """Thin projection adapter wrapping PostgresM01Adapter for M04 consumption."""

    def __init__(self, m01_adapter: PostgresM01Adapter) -> None:
        self._m01 = m01_adapter

    def read_theme_directory(
        self,
        *,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[ThemeDirectoryRow]:
        raw = self._m01.read_theme_directory(scope=scope, purpose=purpose)
        projected = tuple(
            ThemeDirectoryRow(
                raw_subject_id=row.raw_subject_id,
                name=row.name,
                level=row.level,
                parent_source_id=row.parent_source_id,
                ancestors_raw=row.ancestors_raw,
                source=row.source,
                source_version=row.source_version or "",
                source_batch=row.source_batch or "",
            )
            for row in raw.rows
        )
        return ReadResult(
            rows=projected,
            quality=raw.quality,
            source=raw.source,
            scope=raw.scope,
            requested_keys=raw.requested_keys,
            returned_keys=raw.returned_keys,
            diagnostics=raw.diagnostics,
            read_semantics=raw.read_semantics,
        )

    def read_official_l1_catalog(self, *, verified_batch_id, purpose, expected_content_hash):
        return self._m01.read_official_l1_catalog(verified_batch_id=verified_batch_id, purpose=purpose, expected_content_hash=expected_content_hash)

    def read_taxonomy_edges(self, *, purpose, signed_row_count=None, signed_content_hash=None):
        return self._m01.read_taxonomy_edges(purpose=purpose, signed_row_count=signed_row_count, signed_content_hash=signed_content_hash)

    def read_theme_members(
        self,
        *,
        trade_date: date,
        subject_ids: Sequence[str],
        purpose: str,
    ) -> ReadResult[ThemeMemberRow]:
        raw = self._m01.read_theme_members(
            trade_date=trade_date,
            subject_ids=subject_ids,
            purpose=purpose,
        )
        projected = tuple(
            ThemeMemberRow(
                subject_source_id=row.subject_source_id,
                stock_source_id=row.stock_source_id,
                member_date=row.member_date,
                source_batch=row.source_batch,
                subject_name=row.subject_name,
                stock_name=row.name,
            )
            for row in raw.rows
        )
        return ReadResult(
            rows=projected,
            quality=raw.quality,
            source=raw.source,
            scope=raw.scope,
            requested_keys=raw.requested_keys,
            returned_keys=raw.returned_keys,
            diagnostics=raw.diagnostics,
            read_semantics=raw.read_semantics,
        )

    def read_jiuyan_batch(
        self,
        *,
        trade_date: date,
        batch_id: str | None,
        purpose: str,
    ) -> ReadResult[JiuyanBatchRow]:
        raw = self._m01.read_jiuyan_batch(
            trade_date=trade_date,
            batch_id=batch_id,
            purpose=purpose,
        )
        projected = tuple(
            JiuyanBatchRow(
                batch_id=row.batch_id,
                trade_date=row.trade_date,
                source_sha256=row.source_sha256,
                imported_at=row.imported_at,
                group_count=row.declared_group_count,
                member_count=row.declared_member_count,
                groups=tuple(
                    JiuyanRawGroupRow(
                        group_index=g.group_index,
                        action_field_id=g.action_field_id,
                        field_name=g.field_name,
                        reported_count=g.reported_count,
                        reason=g.reason,
                    )
                    for g in row.groups
                ),
                members=tuple(
                    JiuyanRawMemberRow(
                        group_index=m.group_index,
                        member_index=m.member_index,
                        source_stock_code=m.source_stock_code,
                        stock_code=m.stock_code,
                        exchange_prefix=m.exchange_prefix,
                        stock_name=m.stock_name,
                        expound=m.expound,
                    )
                    for m in row.members
                ),
            )
            for row in raw.rows
        )
        return ReadResult(
            rows=projected,
            quality=raw.quality,
            source=raw.source,
            scope=raw.scope,
            requested_keys=raw.requested_keys,
            returned_keys=raw.returned_keys,
            diagnostics=raw.diagnostics,
            read_semantics=raw.read_semantics,
        )

    def read_jyhf_matched_events(
        self,
        *,
        trade_date: date,
        purpose: str,
    ) -> ReadResult[JyhfMatchedEventRow]:
        """OPEN-M04-01: M01 has no authorized JYHF matched-event port; always BLOCKED."""

        return ReadResult(
            rows=(),
            quality="BLOCKED",
            source="M01_JYHF_MATCHED_EVENTS",
            scope=Scope.empty(),
            diagnostics=(
                Diagnostic(
                    code="M04_JYHF_EVENT_PORT_UNAVAILABLE",
                    message=(
                        "M01 does not expose an authorized JYHF matched-event read port "
                        "(OPEN-M04-01); read_jyhf_raw and read_raw_news must not substitute"
                    ),
                ),
            ),
            read_semantics="CURRENT_READ",
        )

    # Stage-2 read-only ports, delegated unchanged (zero SQL here).
    def discover_jiuyan_committed_batch(self, *, trade_date, purpose):
        return self._m01.discover_jiuyan_committed_batch(
            trade_date=trade_date, purpose=purpose)

    def read_df07_limit_facts(self, *, trade_date, purpose):
        return self._m01.read_df07_limit_facts(trade_date=trade_date, purpose=purpose)

    def read_ths_hot_reasons(self, *, trade_date, stock_codes, purpose):
        return self._m01.read_ths_hot_reasons(
            trade_date=trade_date, stock_codes=stock_codes, purpose=purpose)
