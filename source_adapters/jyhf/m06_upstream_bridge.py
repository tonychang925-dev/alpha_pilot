"""【阶段2隔离旧桥 — 正向装配禁用】内存字典 M06 upstream bridge。

13项批复非阻断确认：M06 内存桥停用正向路径、明文隔离标注且正向装配
不可达，不留 fallback。本桥以内存字典自报 SAVED，不是真 M12 pinned
证明；阶段2正向读口是 runtime/e2e_stage2_m06.M12M06UpstreamAdapter
（真 M12Service.read_pinned_asset + descriptor/digest/SAVED 全核）。
runtime 装配根不得 import 本模块；保留本文件仅为旧测试/历史对照，
其绿灯不作阶段2正向证明。

Read-only M04/M05/M12 pinned-asset upstream bridge for M06 Contract v0.1.

Strictly implements M06UpstreamReadPort with explicit pinned-version lookup only:
- Zero get_latest_* methods
- Zero direct SQL or database access
- Zero M01/M02/M03/M07 market-field reads
- Zero raw JYHF/Jiuyan text re-reads
- Zero formal Registry / Live / Scope / AP-R6 CMD writes
- Fail-closed BLOCKED on unprovisioned M05/M12/M04 pinned references
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Mapping, Sequence

from core.contracts.m01 import Diagnostic, DirectorySnapshotView
from core.contracts.m04 import (
    DeterministicRootMapRequest,
    JiuyanEventEvidenceArtifact,
    JiuyanIndustryLogicEvidenceArtifact,
    JyhfEventEvidenceArtifact,
    M04M01ReadPort,
)
from core.contracts.m05 import (
    ArtifactStatus,
    FixedCandidateSet,
    SaveStatus,
)
from core.contracts.m06 import (
    READ_SEMANTICS_PHASE1A,
    LiveMainlineScopeReadResult,
    LiveMainlineScopeRecord,
    M04EvidenceTrack,
    M06UpstreamReadPort,
    PinnedM04TrackReadResult,
    PinnedM05CandidateReadResult,
    PinnedReadStatus,
    WorkshopL1ProofReadResult,
)
from engines.theme_engine.m04_root_evidence import resolve_deterministic_root_map

M04TrackArtifact = (
    JyhfEventEvidenceArtifact
    | JiuyanEventEvidenceArtifact
    | JiuyanIndustryLogicEvidenceArtifact
)


class M06PinnedAssetReadBridge(M06UpstreamReadPort):
    """Read-only pinned-asset upstream port bridge for M06 real-data and deterministic runs.

    Holds explicitly pinned immutable artifacts produced by real upstream modules (e.g., M04
    run_m04_evidence outputs on the 2026-12-03 anchor day) and optionally delegates workshop
    L1 root verification to M04 RC-01(M) public entrypoint. Never reads market fields or raw
    database tables, and exposes a read-only call audit log.
    """

    def __init__(
        self,
        *,
        pinned_m04_tracks: Mapping[
            tuple[M04EvidenceTrack, date, str],
            M04TrackArtifact,
        ] = (),  # type: ignore[assignment]
        pinned_m05_sets: Mapping[str, FixedCandidateSet] = (),  # type: ignore[assignment]
        live_mainline_scopes: Mapping[
            tuple[str, str, date],
            tuple[datetime, LiveMainlineScopeRecord],
        ] = (),  # type: ignore[assignment]
        m04_m01_port_for_rc01: M04M01ReadPort | None = None,
        rc01_directory_view: DirectorySnapshotView | None = None,
    ) -> None:
        self._pinned_m04: dict[tuple[M04EvidenceTrack, date, str], M04TrackArtifact] = (
            dict(pinned_m04_tracks) if pinned_m04_tracks else {}
        )
        self._pinned_m05: dict[str, FixedCandidateSet] = (
            dict(pinned_m05_sets) if pinned_m05_sets else {}
        )
        self._live_scopes: dict[
            tuple[str, str, date], tuple[datetime, LiveMainlineScopeRecord]
        ] = dict(live_mainline_scopes) if live_mainline_scopes else {}
        self._m04_m01_port = m04_m01_port_for_rc01
        self._rc01_directory_view = rc01_directory_view
        self._call_log: list[tuple[str, tuple[object, ...]]] = []

    @property
    def call_log(self) -> tuple[tuple[str, tuple[object, ...]], ...]:
        """Immutable audit trail of every read port method invoked on this bridge."""

        return tuple(self._call_log)

    def read_pinned_m04_track(
        self,
        *,
        track: M04EvidenceTrack,
        trade_date: date,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM04TrackReadResult:
        self._call_log.append(
            ("read_pinned_m04_track", (track.value, trade_date.isoformat(), pinned_version_ref, purpose))
        )
        art = self._pinned_m04.get((track, trade_date, pinned_version_ref))
        if art is None:
            return PinnedM04TrackReadResult(
                track=track,
                trade_date=trade_date,
                read_status=PinnedReadStatus.BLOCKED,
                save_status=None,
                pinned_version_ref=None,
                artifact=None,
                # Contract §3.1 (L862): a BLOCKED pinned M04 track carries no
                # M06 diagnostic of its own; the engine records s_k(d)=BLOCKED
                # and emits the §4 aggregation code (e.g. L1061
                # M06_M04_ALL_TRACKS_BLOCKED / L1064 M06_M04_TRACK_GAP_PARTIAL).
                diagnostics=(),
            )
        return PinnedM04TrackReadResult(
            track=track,
            trade_date=trade_date,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref=pinned_version_ref,
            artifact=art,
            diagnostics=(),
        )

    def read_pinned_m05_candidate_set(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM05CandidateReadResult:
        self._call_log.append(
            ("read_pinned_m05_candidate_set", (pinned_version_ref, purpose))
        )
        cs = self._pinned_m05.get(pinned_version_ref)
        if cs is None:
            return PinnedM05CandidateReadResult(
                read_status=PinnedReadStatus.BLOCKED,
                save_status=None,
                pinned_version_ref=None,
                candidate_set=None,
                diagnostics=(
                    Diagnostic(
                        code="M06_M05_CANDIDATE_DISALLOWED",
                        field="m05_pinned_version_ref",
                        key=(pinned_version_ref,),
                        message=f"pinned M05 FixedCandidateSet {pinned_version_ref!r} not found",
                    ),
                ),
            )
        return PinnedM05CandidateReadResult(
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref=pinned_version_ref,
            candidate_set=cs,
            diagnostics=(),
        )

    def read_live_mainline_scope(
        self,
        *,
        mainline_id: str,
        snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> LiveMainlineScopeReadResult:
        self._call_log.append(
            ("read_live_mainline_scope", (mainline_id, snapshot_version, trade_date.isoformat(), purpose))
        )
        found = self._live_scopes.get((mainline_id, snapshot_version, trade_date))
        if found is None:
            return LiveMainlineScopeReadResult(
                read_status=ArtifactStatus.BLOCKED,
                echoed_snapshot_version=None,
                trade_date=None,
                cutoff_at=None,
                read_semantics=READ_SEMANTICS_PHASE1A,
                is_verified_legal_empty=None,
                record=None,
                diagnostics=(
                    Diagnostic(
                        code="M06_LIVE_SCOPE_UNAVAILABLE",
                        field="m12_live_snapshot_version",
                        key=(mainline_id, snapshot_version),
                        message="M12 RS-05 LIVE_SCOPE snapshot not provisioned (fail-closed BLOCKED)",
                    ),
                ),
            )
        snap_cutoff, rec = found
        return LiveMainlineScopeReadResult(
            read_status=ArtifactStatus.COMPLETE,
            echoed_snapshot_version=snapshot_version,
            trade_date=trade_date,
            cutoff_at=snap_cutoff,
            read_semantics=READ_SEMANTICS_PHASE1A,
            is_verified_legal_empty=False,
            record=rec,
            diagnostics=(),
        )

    def verify_workshop_l1_roots(
        self,
        *,
        member_root_ids: Sequence[str],
        l1_verification_refs: Sequence[str],
        cutoff_at: datetime,
        purpose: str,
    ) -> WorkshopL1ProofReadResult:
        self._call_log.append(
            ("verify_workshop_l1_roots", (tuple(member_root_ids), tuple(l1_verification_refs), purpose))
        )
        if self._m04_m01_port is None:
            return WorkshopL1ProofReadResult(
                read_status=ArtifactStatus.BLOCKED,
                directory_view=None,
                entries=(),
                diagnostics=(
                    Diagnostic(
                        code="M06_L1_VERIFICATION_INVALID",
                        field="l1_verification_refs",
                        message="M04 RC-01(M) port not provisioned for workshop L1 verification",
                    ),
                ),
            )
        # 阶段2：双凭据改形已落（DirectorySnapshotView），但本桥已隔离，
        # workshop 正向供应阶段2不触（OPEN-M06-08 保存域未定）；fail-closed，
        # 不因改形顺手开正向口。
        return WorkshopL1ProofReadResult(
            read_status=ArtifactStatus.BLOCKED,
            directory_view=None,
            entries=(),
            diagnostics=(
                Diagnostic(
                    code="M06_L1_VERIFICATION_STAGE2_PENDING",
                    field="l1_verification_refs",
                    message="workshop L1 positive supply not enabled in stage 2 (isolated legacy bridge; OPEN-M06-08)",
                ),
            ),
        )

__all__ = ["M06PinnedAssetReadBridge"]
