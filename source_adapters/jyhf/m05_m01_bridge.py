"""Read-only M01/M04/M12 upstream boundary bridges for M05 Contract v0.1.2.

Zero direct SQL, zero modifications to M01/M04, zero subject_rank_daily bypass,
zero read_jyhf_raw substitution, and strict fail-closed semantics for unprovisioned
upstream ports (OPEN-M05-01 and M12 history identity prerequisite).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Sequence

from core.contracts.m01 import Diagnostic, DirectorySnapshotView, OfficialL1CatalogSnapshot, TaxonomyEdgesSnapshot
from core.contracts.m05 import (
    READ_SEMANTICS_PHASE1A,
    ArtifactStatus,
    HistoryIdentityRecord,
    HotspotBatchReadResult,
    LivePresenceStatus,
    M01HotspotReadPort,
    M04RootMapEntry,
    M04RootMapPort,
    M12HistoryIdentityPort,
)
from engines.theme_engine.m04_root_evidence import M04RootMapPortAdapter
from source_adapters.market.m01_postgres import PostgresM01Adapter


class M01PostgresM05HotspotBridge(M01HotspotReadPort):
    """Delegates to the M01 snapshot_agg credential-gated hotspot port
    (integration v0.1 §3/§4); zero SQL here, no raw-capture substitution."""

    def __init__(self, m01_adapter: PostgresM01Adapter) -> None:
        self._m01 = m01_adapter

    def read_official_hotspots(self, *, trade_date: date, batch_id: str | None, purpose: str) -> HotspotBatchReadResult:
        return self._m01.read_official_hotspots(trade_date=trade_date, batch_id=batch_id, purpose=purpose)


class M04ToM05RootMapBridge(M04RootMapPort):
    """Thin projection adapter bridging M04 RC-01(M) public entrypoint to M05 M04RootMapPort."""

    def __init__(
        self,
        *,
        catalog_snapshot: OfficialL1CatalogSnapshot,
        taxonomy_snapshot: TaxonomyEdgesSnapshot,
        cutoff_at: datetime,
    ) -> None:
        self._m04_adapter = M04RootMapPortAdapter(
            catalog_snapshot=catalog_snapshot,
            taxonomy_snapshot=taxonomy_snapshot,
            cutoff_at=cutoff_at,
        )

    def resolve_deterministic_roots(
        self,
        *,
        subject_keys: Sequence[str],
        directory_view: DirectorySnapshotView | None,
        purpose: str,
    ) -> tuple[M04RootMapEntry, ...]:
        raw_entries = self._m04_adapter.resolve_deterministic_roots(
            subject_keys=subject_keys,
            directory_view=directory_view,
            purpose=purpose,
        )
        return tuple(
            M04RootMapEntry(
                raw_subject_key=e.raw_subject_key,
                status=ArtifactStatus(e.status.value),
                verified_l1_root_id=e.verified_l1_root_id,
                root_mapping_path=tuple(e.root_mapping_path),
                diagnostics=tuple(e.diagnostics),
                mapping_paths=tuple(tuple(x) for x in e.mapping_paths),
            )
            for e in raw_entries
        )


class M12HistoryIdentityUnavailablePort(M12HistoryIdentityPort):
    """Fail-closed M12 read-only history identity boundary while M12 is unprovisioned."""

    def read_root_history_identity(
        self,
        *,
        trade_date: date,
        root_id: str,
        m12_snapshot_version: str | None,
        purpose: str,
    ) -> HistoryIdentityRecord:
        return HistoryIdentityRecord(
            root_id=root_id,
            registry_status=ArtifactStatus.BLOCKED,
            active_permanent_mainline_ids=(),
            live_status=LivePresenceStatus.LIVE_UNAVAILABLE,
            live_mainline_id=None,
            echoed_m12_snapshot_version=None,
            diagnostics=(
                Diagnostic(
                    code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                    field="m12_history_port",
                    key=(root_id, trade_date.isoformat()),
                    message=(
                        "M12 read-only history identity port is not yet provisioned "
                        "(M05 upstream hard prerequisite; fail-closed BLOCKED)"
                    ),
                ),
            ),
        )
