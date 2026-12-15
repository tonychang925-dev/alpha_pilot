"""AlphaPilot stage-5b RS-05 narrow-seed consumer types.

Only immutable types shared by M12 and its consumers live here, so a
theme engine never has to import the M12 service or the runtime loader.

Honest boundary: a :class:`Stage5bSeedProof` is an in-process registry
entry issued by ``M12Service`` after it re-reads and re-validates the
whole six-snapshot package.  It is not a cryptographic boundary and it
does not defend against malicious in-process code forging a callback;
it prevents caller-filled booleans, cross-principal / cross-schema /
cross-date replay and ordinary assembly misuse, at the same trust level
as the existing M12 projection registry.

The temporary role sidecar is evidence only.  Nothing in this module
turns a temporary leader or second leader into a formal leader or
zhongjun, sets a CMD flag, or invents a confirmation time.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable


@dataclass(frozen=True)
class Stage5bSeedProof:
    """One M12-issued, registry-bound seed consumption proof.

    ``proof_id`` and ``projection_ids`` are runtime gate identifiers:
    they must never enter an asset digest preimage or natural key.
    Asset evidence binds the package id, the six snapshot versions and
    the six content digests instead.
    """

    proof_id: str
    package_id: str
    schema: str
    principal_id: str
    correlation_id: str
    target_trade_date: date
    request_cutoff_at: datetime
    # (domain, snapshot_version, content_digest) for all six domains,
    # in the closed package order, including domains this principal
    # may not read: package integrity, never record carry-over.
    snapshot_identities: tuple[tuple[str, str, str], ...]
    authorized_domains: tuple[str, ...]
    # (domain, projection_id) for exactly the authorized projections
    # the caller actually read through the public M12 read port.
    projection_ids: tuple[tuple[str, str], ...]
    issued_by_read_port_id: str


@dataclass(frozen=True)
class TemporaryRoleSidecarEntry:
    """Temporary-anchor evidence for one Live mainline (never formal)."""

    mainline_id: str
    presence_state: str  # TEMPORARY_PRESENT / IDENTITY_UNKNOWN
    temporary_leader_stock_id: str | None
    temporary_second_leader_stock_id: str | None
    source_record_refs: tuple[str, ...]
    evidence_ref: str


@dataclass(frozen=True)
class Stage5bSeedConsumption:
    """Proof plus sidecar plus the M12-bound verification callback.

    ``verify_proof`` may only be bound by the assembly root to
    ``M12Service.verify_stage5b_seed_proof`` (partially applied as
    needed); consumers call it and turn ``False`` into their contract
    BLOCKED shape.  See the module docstring for the trust level.
    """

    proof: Stage5bSeedProof
    role_sidecar: tuple[TemporaryRoleSidecarEntry, ...]
    verify_proof: Callable[..., bool]
    # Current consumption context supplied by the assembly root,
    # independently of the proof object.  Required, non-blank, and
    # never defaulted from ``proof.correlation_id``: a proof issued
    # under another correlation must fail verification, not define
    # its own expected value.
    expected_correlation_id: str
    # (mainline_id, exact missing subject keys) from the proved scope
    # records; empty tuple per complete line.
    scope_missing_keys: tuple[tuple[str, tuple[str, ...]], ...] = ()
    # Exact proved active-pool qualification keys
    # (stock_id, domain_type, domain_id, path_id).
    active_pool_keys: tuple[tuple[str, str, str, str], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.expected_correlation_id, str) \
                or not self.expected_correlation_id.strip():
            raise ValueError(
                "expected_correlation_id must be a non-blank string "
                "supplied by the assembly root")
