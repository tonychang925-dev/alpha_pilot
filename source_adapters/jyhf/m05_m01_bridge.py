"""Read-only M01/M04/M12 upstream boundary bridges for M05 Contract v0.1.2.

Zero direct SQL, zero modifications to M01/M04, zero subject_rank_daily bypass,
zero read_jyhf_raw substitution, and strict fail-closed semantics for unprovisioned
upstream ports (OPEN-M05-01 and M12 history identity prerequisite).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Sequence

from core.contracts.m01 import Diagnostic, indicator_availability
from core.contracts.m04 import M04M01ReadPort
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
    """Fail-closed M01 -> M05 official hotspot read port bridge.

    Because M01 main does not yet expose an authorized standardized official hotspot
    public read port (OPEN-M05-01; EVENT.JYHF=UNKNOWN_OFFICIAL_HOTSPOT_ENTRYPOINT),
    this bridge strictly fails closed with BLOCKED + M05_HOTSPOT_PORT_BLOCKED,
    never directly querying subject_rank_daily and never substituting read_jyhf_raw.
    """

    def __init__(self, m01_adapter: PostgresM01Adapter) -> None:
        self._m01 = m01_adapter

    def read_official_hotspots(
        self,
        *,
        trade_date: date,
        batch_id: str | None,
        purpose: str,
    ) -> HotspotBatchReadResult:
        availability = indicator_availability("EVENT.JYHF")
        return HotspotBatchReadResult(
            status=ArtifactStatus.BLOCKED,
            batch_id=None,
            source="M01_OFFICIAL_HOTSPOTS",
            records=(),
            read_semantics=READ_SEMANTICS_PHASE1A,
            diagnostics=(
                Diagnostic(
                    code="M05_HOTSPOT_PORT_BLOCKED",
                    field="m01_hotspot_port",
                    key=(trade_date.isoformat(), purpose),
                    message=(
                        "M01 does not expose an authorized official hotspot public read port "
                        f"(OPEN-M05-01; EVENT.JYHF={availability.status.value}/{availability.reason}); "
                        "direct subject_rank_daily query and read_jyhf_raw substitution are forbidden"
                    ),
                ),
            ),
        )


class M04ToM05RootMapBridge(M04RootMapPort):
    """Thin projection adapter bridging M04 RC-01(M) public entrypoint to M05 M04RootMapPort."""

    def __init__(
        self,
        m04_m01_port: M04M01ReadPort,
        *,
        cutoff_at: datetime | None = None,
    ) -> None:
        self._m04_adapter = M04RootMapPortAdapter(m04_m01_port, cutoff_at=cutoff_at)

    def resolve_deterministic_roots(
        self,
        *,
        subject_keys: Sequence[str],
        directory_view: tuple[str, str, str] | None,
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
