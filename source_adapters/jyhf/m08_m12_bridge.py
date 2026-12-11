"""Read-only / fail-closed M12 upstream & handover boundary adapters for M08 Contract v0.1.1.

Zero direct SQL, zero database connections, zero ATA/PostgreSQL/Redis access,
zero fabricated SAVED metadata, zero mocked/stubbed M06 or M07 payloads,
and zero formal ledger (Registry/Live/Scope/AP-R6 CMD) writes.
"""

from __future__ import annotations

from datetime import datetime

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    ArtifactStatus,
    CandidateDiscoveryRunOutput,
    SaveStatus,
)
from core.contracts.m08 import (
    AdjudicationHandoverReceipt,
    M12AdjudicationAssetReadPort,
    M12AdjudicationHandoverPort,
    MainlineAdjudicationBatchResult,
    PinnedM05ReadResult,
    PinnedM06ReadResult,
    PinnedM07ReadResult,
)
from engines.decision_engine.m08_mainline_adjudication import (
    is_forbidden_implicit_version,
)


class M12AdjudicationFailClosedReadBridge(M12AdjudicationAssetReadPort):
    """Fail-closed M12 pinned asset read boundary while M06/M07/M12 are unprovisioned on main.

    Faithfully projects a real baseline M05 CandidateDiscoveryRunOutput without ever
    fabricating SaveStatus.SAVED or pinned_version_ref, and fail-closes M06/M07 reads
    with ArtifactStatus.BLOCKED and explicit diagnostics.
    """

    def __init__(
        self,
        *,
        real_m05_output: CandidateDiscoveryRunOutput | None = None,
    ) -> None:
        self._real_m05_output = real_m05_output

    def read_pinned_m05_candidate_set(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM05ReadResult:
        if is_forbidden_implicit_version(pinned_version_ref):
            return PinnedM05ReadResult(
                read_status=ArtifactStatus.BLOCKED,
                save_status=SaveStatus.NOT_ATTEMPTED,
                pinned_version_ref=None,
                candidate_set=None,
                diagnostics=(
                    Diagnostic(
                        code="M08_M05_BATCH_BLOCKED",
                        field="pinned_version_ref",
                        key=(str(pinned_version_ref), purpose),
                        message="Implicit or empty pinned_version_ref is forbidden on M12 read port",
                    ),
                ),
            )

        if self._real_m05_output is None:
            return PinnedM05ReadResult(
                read_status=ArtifactStatus.BLOCKED,
                save_status=SaveStatus.NOT_ATTEMPTED,
                pinned_version_ref=None,
                candidate_set=None,
                diagnostics=(
                    Diagnostic(
                        code="M12_M05_PINNED_READ_UNPROVISIONED",
                        field="m12_read_port",
                        key=(pinned_version_ref, purpose),
                        message=(
                            "M12 pinned M05 read storage is not yet provisioned on main baseline; "
                            "fail-closed BLOCKED without fabricating SAVED"
                        ),
                    ),
                ),
            )

        out = self._real_m05_output
        if out.job_status is ArtifactStatus.FAILED or (
            out.candidate_set is not None
            and out.candidate_set.artifact_status is ArtifactStatus.FAILED
        ):
            diags = list(out.handover_diagnostics)
            if out.candidate_set is not None:
                diags.extend(out.candidate_set.diagnostics)
            return PinnedM05ReadResult(
                read_status=ArtifactStatus.FAILED,
                save_status=out.save_status,
                pinned_version_ref=out.pinned_version_ref,
                candidate_set=out.candidate_set,
                diagnostics=tuple(diags),
            )

        upstream_diags: list[Diagnostic] = list(out.handover_diagnostics)
        if out.candidate_set is not None:
            upstream_diags.extend(out.candidate_set.diagnostics)

        # Only return COMPLETE when real M05 output was genuinely SAVED under exact pinned_version_ref
        if (
            out.candidate_set is not None
            and out.save_status is SaveStatus.SAVED
            and out.pinned_version_ref == pinned_version_ref
        ):
            return PinnedM05ReadResult(
                read_status=ArtifactStatus.COMPLETE,
                save_status=out.save_status,
                pinned_version_ref=out.pinned_version_ref,
                candidate_set=out.candidate_set,
                diagnostics=tuple(upstream_diags),
            )

        upstream_diags.append(
            Diagnostic(
                code="M12_M05_NOT_PINNED_OR_UNPROVISIONED",
                field="m05_read",
                key=(pinned_version_ref, purpose),
                message=(
                    f"Real M05 baseline output is not pinned in M12 "
                    f"(save_status={out.save_status.value}, "
                    f"artifact_status={out.candidate_set.artifact_status.value if out.candidate_set else None}, "
                    f"pinned_version_ref={out.pinned_version_ref!r}); fail-closed BLOCKED"
                ),
            )
        )
        return PinnedM05ReadResult(
            read_status=ArtifactStatus.BLOCKED,
            save_status=out.save_status,
            pinned_version_ref=out.pinned_version_ref,
            candidate_set=out.candidate_set,
            diagnostics=tuple(upstream_diags),
        )

    def read_pinned_m06_logic_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM06ReadResult:
        return PinnedM06ReadResult(
            read_status=ArtifactStatus.BLOCKED,
            result=None,
            diagnostics=(
                Diagnostic(
                    code="M12_M06_PINNED_READ_UNPROVISIONED",
                    field="m06_read",
                    key=(pinned_version_ref, purpose),
                    message=(
                        "Real M06 producer and M12 pinned read port are not yet merged/provisioned "
                        "on main baseline; fail-closed BLOCKED without fabricating M06 payloads"
                    ),
                ),
            ),
        )

    def read_pinned_m07_market_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM07ReadResult:
        return PinnedM07ReadResult(
            read_status=ArtifactStatus.BLOCKED,
            result=None,
            diagnostics=(
                Diagnostic(
                    code="M12_M07_PINNED_READ_UNPROVISIONED",
                    field="m07_read",
                    key=(pinned_version_ref, purpose),
                    message=(
                        "Real M07 producer and M12 pinned read port are not yet merged/provisioned "
                        "on main baseline; fail-closed BLOCKED without fabricating M07 payloads "
                        "or defaulting has_internal_scope_conflict"
                    ),
                ),
            ),
        )


class M12AdjudicationFailClosedHandoverBridge(M12AdjudicationHandoverPort):
    """Fail-closed M12 append-only RW handover boundary while M12 persistence is unprovisioned."""

    def save_adjudication_batch(
        self,
        batch_result: MainlineAdjudicationBatchResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> AdjudicationHandoverReceipt:
        return AdjudicationHandoverReceipt(
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            echoed_content_digest=None,
            error_code="M08_M12_SAVE_FAILED",
        )


__all__ = [
    "M12AdjudicationFailClosedHandoverBridge",
    "M12AdjudicationFailClosedReadBridge",
]
