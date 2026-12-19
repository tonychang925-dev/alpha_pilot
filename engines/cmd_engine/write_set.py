"""AlphaPilot CMD slice 2: four-domain write-set executors.

Implements the slice-2 write-set stage behind
``CmdChainService._cas_stage`` (issue #15 dispatch 7859533600):

- SS2.11.1 SpecDerivation lock recomputation: the draft's frozen
  expected_effect_specs must equal the in-lock derivation exactly;
  a missing or divergent spec set is a deterministic BLOCKED.
- SS7.2 / SS7.3 main-transaction write set: DomainEventLedger domain
  events, CommandLedger, produced FormalHistorySnapshot sections
  with SnapshotVersionRegistry + CMDManifest + PublicationSet +
  companion bindings, ActivePoolSegmentProjection (SS5.0.3),
  intermediate-state registration / release (SS2.13),
  CommandAuditLedger, in-transaction readback three-way comparison
  (SS7.5) and AppliedCommandReceipt.
- SS10.4 Root three-way grid for ESTABLISH_MAINLINE /
  RESTART_MAINLINE against the InitializationBaseline historical
  Root sets (SS2.14 / SS6.1).
- Contract AC-06 / SS7.10 dual-shape post-commit readback records
  (SNAPSHOT_READBACK and LEDGER_ONLY_READBACK), produced by
  ``produce_readback_records`` after the main transaction commits.

Four domains (Contract SS1.2): domain 1 mainline identity / scope /
formal fade and formal observation annotation; domain 2 formal
roles (T-1 prior anchor plus same-day change; FORMAL_ZHONGJUN stays
BLOCKED under UB-04); domain 3 formal pool qualification (MAINLINE
and INDEPENDENT_TWO_BOARD share the CMD write port, RW observation
pool stays separate; INDEPENDENT_TWO_BOARD admission stays BLOCKED
under UB-15); domain 4 per-case catch-up (shape and blocking only --
``catchup_locked`` drafts never reach this module).

No fallback, no mock, no silent skip: every guard failure is either
a Slice2Blocked deterministic rejection (audited by the caller under
the environment lock) or a CmdContractError consistency failure
that rolls the whole transaction back.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from core.contracts.cmd import (
    CmdContractError,
    build_readback_record,
    canonical_encode,
    classify_root_overlap,
    derive_conflict_domains,
    derive_section54_row,
    derive_spec_derivation,
    digest_of,
    execution_idempotency_key,
    sha256_hex,
    _payload_mapping,
)

SNAPSHOT_AS_OF_BASIS = {
    "REGISTRY_LIVE_IDENTITY": "REGISTRY_LEDGER_AS_OF",
    "LIVE_SCOPE": "LIVE_SCOPE_LEDGER_AS_OF",
    "PRIOR_ROLE_T_MINUS_1": "T_MINUS_1_PRIOR_ANCHOR",
    "ACTIVE_POOL_T_MINUS_1": "T_MINUS_1_POOL_BASELINE",
    "FORMAL_FADE_CMD": "FORMAL_FADE_LEDGER_AS_OF",
    "OBSERVATION_POOL_T_MINUS_1": "T_MINUS_1_POOL_BASELINE",
    "FORMAL_ANNOTATION": "FORMAL_ANNOTATION_LEDGER_AS_OF",
    "SAME_DAY_ROLE_AS_OF_T": "LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T",
}

SEVEN_FORMAL_DOMAINS = (
    "REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE", "PRIOR_ROLE_T_MINUS_1",
    "SAME_DAY_ROLE_AS_OF_T", "ACTIVE_POOL_T_MINUS_1", "FORMAL_FADE_CMD",
    "FORMAL_ANNOTATION",
)

# SS2.13.1 deterministic affected-consumer-scope map per state kind.
_INTERMEDIATE_SCOPES = {
    "FADE_CONFIRMED_NOT_EXITED": (
        "REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE", "PRIOR_ROLE_T_MINUS_1",
        "SAME_DAY_ROLE_AS_OF_T", "ACTIVE_POOL_T_MINUS_1"),
    "LIVE_EXITED_POOL_PENDING": ("ACTIVE_POOL_T_MINUS_1",),
    "SCOPE_CHANGED_ROLE_POOL_PENDING": (
        "LIVE_SCOPE", "PRIOR_ROLE_T_MINUS_1", "SAME_DAY_ROLE_AS_OF_T",
        "ACTIVE_POOL_T_MINUS_1"),
}
_INTERMEDIATE_RELEASE_CONDITION = {
    "FADE_CONFIRMED_NOT_EXITED": "EXIT_LIVE_APPLIED",
    "LIVE_EXITED_POOL_PENDING": "POOL_QUALIFICATIONS_RESOLVED",
    "SCOPE_CHANGED_ROLE_POOL_PENDING": "ROLE_POOL_COMMANDS_RESOLVED",
}

_POOL_EXIT_REASONS_STANDALONE = frozenset({
    "EXIT_RECOMMENDED_MA10_BREAK", "EXIT_RECOMMENDED_FORMAL_FADE",
    "EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE",
})
_POOL_EXIT_REASONS_FADE = frozenset({
    "EXIT_RECOMMENDED_FORMAL_FADE",
    "EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE",
})


class Slice2Blocked(CmdContractError):
    """Deterministic slice-2 guard rejection: the caller finalises
    it as an audited BLOCKED terminal state under the lock."""

    def __init__(self, failure_code: str, detail_ref: str):
        super().__init__(f"{failure_code}: {detail_ref}")
        self.failure_code = failure_code
        self.detail_ref = detail_ref


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _db_now(store) -> datetime:
    """SS7.3: cmd_applied_at comes from the in-lock database clock
    (clock_timestamp()), never from a caller-side wall clock."""
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT clock_timestamp()")
            value = cursor.fetchone()[0]
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise CmdContractError(
            "clock_timestamp() did not return an aware datetime (SS7.3)")
    return value


def spec_signature(command_kind: str, typed_payload) -> tuple:
    """(object_kind, domain, spec_ordinal) per SS2.11.1 spec."""
    return tuple(
        (spec["object_kind"], spec["domain"], spec["spec_ordinal"])
        for spec in derive_spec_derivation(command_kind, typed_payload))


def _refs(typed: dict, name: str, *, required: bool = True) -> tuple:
    value = typed.get(name)
    if value is None:
        if required:
            raise Slice2Blocked(
                "PAYLOAD_FIELD_MISSING", f"SS3.1:typed_payload.{name}")
        return ()
    if isinstance(value, str) or not isinstance(value, (tuple, list)):
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED", f"SS3.1:typed_payload.{name}")
    out = tuple(value)
    if any(type(v) is not str or not v for v in out):
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED", f"SS3.1:typed_payload.{name}")
    if tuple(sorted(set(out))) != out:
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED",
            f"SS3.1:typed_payload.{name}:must-be-sorted-unique")
    if required and not out:
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MISSING", f"SS3.1:typed_payload.{name}")
    return out


def _req_str(typed: dict, name: str) -> str:
    value = typed.get(name)
    if type(value) is not str or not value:
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MISSING", f"SS3.1:typed_payload.{name}")
    return value


def _opt_str(typed: dict, name: str):
    value = typed.get(name)
    if value is None:
        return None
    if type(value) is not str or not value:
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED", f"SS3.1:typed_payload.{name}")
    return value


def _tuplify(value):
    if isinstance(value, dict):
        return tuple(sorted(
            (k, _tuplify(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_tuplify(v) for v in value)
    return value


def _body_tuple(body: dict) -> tuple:
    return _tuplify(body)


# ---------------------------------------------------------------------------
# Ledger reduction (SS2.14): BaselineSource + DomainEventLedger bodies.
# ---------------------------------------------------------------------------

def _reduce(store, binding_digest: str) -> dict:
    rows = store.fetch_rows(
        "domain_event_ledger",
        {"environment_binding_digest": binding_digest})
    rows.sort(key=lambda r: (r["cmd_applied_at"], r["domain_event_id"]))
    state = {
        "registry": {}, "scopes": {}, "fades": {}, "exits": {},
        "annotations": {}, "tenures": {}, "tenure_versions": [],
        "change_events": [], "pool_segments": {}, "pool_exits": {},
        "event_ids": [],
    }
    for row in rows:
        body = row["event_body"]
        if isinstance(body, list):
            body = {k: v for k, v in body}
        state["event_ids"].append(row["domain_event_id"])
        kind = body.get("record_kind")
        if kind == "REGISTRY_RECORD":
            state["registry"][body["mainline_id"]] = body
        elif kind == "SCOPE_RECORD":
            state["scopes"][body["mainline_id"]] = body
        elif kind == "FADE_CONFIRMATION_EVENT":
            state["fades"][(body["mainline_id"],
                            body["identity_cycle_id"])] = body
        elif kind == "LIVE_EXIT_EVENT":
            state["exits"][(body["mainline_id"],
                            body["identity_cycle_id"])] = body
        elif kind == "MAINLINE_ANNOTATION":
            state["annotations"][(body["mainline_id"],
                                  body["identity_cycle_id"])] = body
        elif kind == "ROLE_TENURE":
            state["tenures"][body["role_record_id"]] = body
            state["tenure_versions"].append(body)
        elif kind == "ROLE_CHANGE_EVENT":
            state["change_events"].append(body)
        elif kind == "POOL_QUALIFICATION_RECORD":
            state["pool_segments"][body["qualification_segment_id"]] = body
        elif kind == "POOL_EXIT_EVENT":
            state["pool_exits"][body["qualification_segment_id"]] = body
    return state


def _active_tenure(state, mainline_id, cycle_id, role_type):
    for body in state["tenures"].values():
        if body["mainline_id"] == mainline_id and \
                body["identity_cycle_id"] == cycle_id and \
                body["role_type"] == role_type and \
                body["valid_to"] is None:
            return body
    return None


def _active_pool_segments(state, *, mainline_id=None, cycle_id=None):
    out = []
    for segment_id, body in state["pool_segments"].items():
        if segment_id in state["pool_exits"]:
            continue
        if mainline_id is not None and body["domain_id"] != mainline_id:
            continue
        if cycle_id is not None and \
                body.get("identity_cycle_id") != cycle_id:
            continue
        out.append(body)
    return sorted(out, key=lambda b: b["qualification_segment_id"])


def _active_intermediates(store, binding_digest):
    registrations = store.fetch_rows(
        "intermediate_state_registration",
        {"environment_binding_digest": binding_digest})
    released = {
        r["intermediate_state_ref"]
        for r in store.fetch_rows(
            "intermediate_state_release_event",
            {"environment_binding_digest": binding_digest})}
    return [r for r in registrations
            if r["intermediate_state_id"] not in released]


def _baseline_payload(store, binding_digest, domain):
    rows = store.fetch_rows(
        "initialization_baseline",
        {"environment_binding_digest": binding_digest,
         "snapshot_domain": domain})
    if not rows:
        return None
    if len(rows) > 1:
        raise CmdContractError(
            f"multiple initialization baselines for {domain} in one "
            "environment; reduction refused (SS2.14)")
    return rows[0]


def _historical_root_sets(baseline_row):
    """historical_identity_root_sets as {mainline_id: (roots, ...)}."""
    if baseline_row is None:
        return None
    payload = baseline_row["baseline_payload"]
    sets = payload.get("historical_identity_root_sets")
    if sets is None:
        return None
    out = {}
    for mainline_id, roots in sets.items():
        out[mainline_id] = tuple(roots)
    return out


# ---------------------------------------------------------------------------
# Per-kind planners.  A planner validates every guard against the
# reduced state and returns a plan dict:
#   events: [(domain, object_key tuple, event_kind, mutation, body)]
#   effect_refs: [(object_kind, domain, object_id, object_key tuple)]
#     aligned with the SS2.11.1 spec order
#   bindings: establish_key_bindings tuple (or ())
#   projections_add / projections_delete: pool projection side effects
#   intermediates_add: [registration row dicts]
#   intermediates_release: [(registration row, condition)]
# Planners write nothing; apply_write_set performs every write after
# the attempt is registered.
# ---------------------------------------------------------------------------


def _plan_registry_scope(*, state, typed, business_date, mainline_id,
                         cycle_id, scope_version, is_live=True):
    roots = _refs(typed, "member_root_ids")
    stocks = _refs(typed, "member_stock_ids")
    registry_body = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": mainline_id,
        "identity_cycle_id": cycle_id,
        "is_live": is_live,
        "identity_status": None,
        "current_scope_version": scope_version,
        "member_root_ids": list(roots),
        "business_effective_date": business_date,
    }
    scope_body = {
        "record_kind": "SCOPE_RECORD",
        "mainline_id": mainline_id,
        "identity_cycle_id": cycle_id,
        "scope_version": scope_version,
        "member_root_ids": list(roots),
        "member_stock_ids": list(stocks),
        "scope_members_verified": True,
        "member_overrides": [],
        "business_effective_date": business_date,
    }
    return registry_body, scope_body


def _live_registry(state, typed):
    mainline_id = _req_str(typed, "mainline_id")
    body = state["registry"].get(mainline_id)
    if body is None:
        raise Slice2Blocked(
            "TARGET_MAINLINE_MISSING",
            f"SS2.5:no REGISTRY_RECORD for {mainline_id}")
    if body["is_live"] is not True:
        raise Slice2Blocked(
            "TARGET_MAINLINE_NOT_LIVE",
            f"SS2.7/SS2.9:command pre-state requires is_live True "
            f"for {mainline_id}")
    return mainline_id, body


def _plan_establish(ctx):
    typed, state = ctx["typed"], ctx["state"]
    baseline_row = _baseline_payload(
        ctx["store"], ctx["binding_digest"], "REGISTRY_LIVE_IDENTITY")
    root_sets = _historical_root_sets(baseline_row)
    if root_sets is None:
        raise Slice2Blocked(
            "ROOT_GRID_BASELINE_MISSING",
            "SS10.4:baseline historical_identity_root_sets missing; "
            "ESTABLISH fails closed UNKNOWN/BLOCKED")
    queue_roots = _refs(typed, "root_identity_refs")
    all_baseline_roots = tuple(sorted(
        {r for roots in root_sets.values() for r in roots}))
    verdict = classify_root_overlap(
        queue_root_refs=queue_roots, baseline_root_refs=all_baseline_roots)
    if verdict["status"] == "HELD_UB18":
        raise Slice2Blocked(
            "ROOT_GRID_UB18_HELD",
            "SS10.4:non-same-set historical Root overlap stays HELD "
            "under UB-18")
    if verdict["status"] == "RESTART_SAME_SET":
        raise Slice2Blocked(
            "ROOT_GRID_SAME_SET_USE_RESTART",
            "SS10.4:a Root set identical to a historical set must "
            "enter through RESTART_MAINLINE, not ESTABLISH_MAINLINE")
    mainline_id = _req_str(typed, "mainline_id")
    if mainline_id in state["registry"]:
        raise Slice2Blocked(
            "MAINLINE_ALREADY_REGISTERED",
            f"SS2.5:{mainline_id} already has a REGISTRY_RECORD")
    cycle_id = _opt_str(typed, "identity_cycle_id") or \
        f"{mainline_id}:cycle-1"
    scope_version = f"scope:{mainline_id}:{cycle_id}:v1"
    registry_body, scope_body = _plan_registry_scope(
        state=state, typed=typed,
        business_date=ctx["business_date"], mainline_id=mainline_id,
        cycle_id=cycle_id, scope_version=scope_version)
    return {
        "events": [
            ("REGISTRY_LIVE_IDENTITY", ("REGISTRY_LIVE_IDENTITY",
                                        (mainline_id,)),
             "REGISTRY_RECORD", "CREATE", registry_body),
            ("LIVE_SCOPE", ("LIVE_SCOPE", (mainline_id,)),
             "SCOPE_RECORD", "CREATE", scope_body),
        ],
        "effect_refs": [
            ("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY", mainline_id,
             ("REGISTRY_LIVE_IDENTITY", (mainline_id,))),
            ("SCOPE_RECORD", "LIVE_SCOPE", scope_version,
             ("LIVE_SCOPE", (mainline_id,))),
        ],
        "bindings": (
            ("allocated_mainline_id", mainline_id),
            ("identity_cycle_id", cycle_id),
            ("scope_version", scope_version),
            ("current_scope_version", scope_version)),
        "mainline_id": mainline_id, "cycle_id": cycle_id,
    }


def _plan_restart(ctx):
    typed, state = ctx["typed"], ctx["state"]
    mainline_id = _req_str(typed, "mainline_id")
    old = state["registry"].get(mainline_id)
    if old is None:
        raise Slice2Blocked(
            "TARGET_MAINLINE_MISSING",
            f"SS10.4:RESTART requires an existing identity for "
            f"{mainline_id}")
    if old["is_live"] is True:
        raise Slice2Blocked(
            "TARGET_MAINLINE_STILL_LIVE",
            "SS10.4:RESTART requires the prior cycle to be exited")
    baseline_row = _baseline_payload(
        ctx["store"], ctx["binding_digest"], "REGISTRY_LIVE_IDENTITY")
    root_sets = _historical_root_sets(baseline_row)
    if root_sets is None:
        raise Slice2Blocked(
            "ROOT_GRID_BASELINE_MISSING",
            "SS10.4:baseline historical_identity_root_sets missing; "
            "fail-closed UNKNOWN/BLOCKED")
    # SS10.4 three-way grid: the historical Root set of the restart
    # target comes from the baseline historical sets when the target
    # is a baseline-era identity, and from the ledger-reduced Scope
    # of its exited cycle otherwise (the grid's second leg).
    if mainline_id in root_sets:
        historical_roots = root_sets[mainline_id]
    else:
        old_scope = state["scopes"].get(mainline_id)
        if old_scope is None:
            raise Slice2Blocked(
                "ROOT_GRID_BASELINE_MISSING",
                "SS10.4:no historical Root set for the restart "
                "target in baseline or ledger Scope; fail-closed")
        historical_roots = tuple(old_scope["member_root_ids"])
    queue_roots = _refs(typed, "root_identity_refs")
    verdict = classify_root_overlap(
        queue_root_refs=queue_roots,
        baseline_root_refs=historical_roots)
    if verdict["status"] != "RESTART_SAME_SET":
        raise Slice2Blocked(
            "ROOT_GRID_NOT_SAME_SET",
            f"SS10.4:RESTART requires the same-set cell, got "
            f"{verdict['status']} ({verdict['diagnostic']})")
    cycle_id = _req_str(typed, "identity_cycle_id")
    if cycle_id == old["identity_cycle_id"]:
        raise Slice2Blocked(
            "IDENTITY_CYCLE_REUSED",
            "SS10.4:a restart opens a NEW identity_cycle_id")
    scope_version = f"scope:{mainline_id}:{cycle_id}:v1"
    registry_body, scope_body = _plan_registry_scope(
        state=state, typed=typed,
        business_date=ctx["business_date"], mainline_id=mainline_id,
        cycle_id=cycle_id, scope_version=scope_version)
    return {
        "events": [
            ("REGISTRY_LIVE_IDENTITY", ("REGISTRY_LIVE_IDENTITY",
                                        (mainline_id,)),
             "REGISTRY_RECORD", "CREATE", registry_body),
            ("LIVE_SCOPE", ("LIVE_SCOPE", (mainline_id,)),
             "SCOPE_RECORD", "CREATE", scope_body),
        ],
        "effect_refs": [
            ("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY", mainline_id,
             ("REGISTRY_LIVE_IDENTITY", (mainline_id,))),
            ("SCOPE_RECORD", "LIVE_SCOPE", scope_version,
             ("LIVE_SCOPE", (mainline_id,))),
        ],
        "bindings": (
            ("identity_cycle_id", cycle_id),
            ("scope_version", scope_version),
            ("current_scope_version", scope_version)),
        "mainline_id": mainline_id, "cycle_id": cycle_id,
    }


def _plan_confirm_fade(ctx):
    typed, state = ctx["typed"], ctx["state"]
    mainline_id, registry = _live_registry(state, typed)
    cycle_id = registry["identity_cycle_id"]
    if _opt_str(typed, "identity_cycle_id") not in (None, cycle_id):
        raise Slice2Blocked(
            "IDENTITY_CYCLE_MISMATCH",
            "SS2.7.1:payload cycle must equal the current Live cycle")
    if (mainline_id, cycle_id) in state["fades"]:
        raise Slice2Blocked(
            "FADE_ALREADY_CONFIRMED",
            "SS2.7.1:duplicate CONFIRM_FADE for one cycle is BLOCKED")
    if typed.get("fade_source_kind") != "FORMAL":
        raise Slice2Blocked(
            "FADE_SOURCE_NOT_FORMAL",
            "SS2.7.1:only an M09 R1 formal structural asset may "
            "confirm a fade (UB-16)")
    candidate_digest = _req_str(typed, "candidate_digest")
    if len(candidate_digest) != 64 or \
            any(c not in "0123456789abcdef" for c in candidate_digest):
        raise Slice2Blocked(
            "CANDIDATE_DIGEST_MALFORMED",
            "SS2.7.1:candidate_digest must be 64 lowercase hex")
    scope = state["scopes"].get(mainline_id)
    if scope is None:
        raise Slice2Blocked(
            "COMPANION_SCOPE_MISSING",
            "SS2.7.1:no companion SCOPE_RECORD for the fade target")
    if _req_str(typed, "candidate_scope_version") != \
            scope["scope_version"]:
        raise Slice2Blocked(
            "CANDIDATE_SCOPE_VERSION_MISMATCH",
            "SS2.7.1:candidate_scope_version must equal the parent "
            "Scope version")
    registry_version = ctx["latest_snapshot_version"](
        "REGISTRY_LIVE_IDENTITY")
    if registry_version is None or \
            _req_str(typed, "candidate_live_snapshot_version") != \
            registry_version:
        raise Slice2Blocked(
            "CANDIDATE_SNAPSHOT_VERSION_MISMATCH",
            "SS2.7.1:candidate_live_snapshot_version must equal the "
            "parent identity snapshot version")
    fade_event_id = _uid("fade")
    body = {
        "record_kind": "FADE_CONFIRMATION_EVENT",
        "fade_event_id": fade_event_id,
        "mainline_id": mainline_id,
        "identity_cycle_id": cycle_id,
        "business_effective_date": ctx["business_date"],
        "candidate_asset_ref": _req_str(typed, "candidate_asset_ref"),
        "candidate_version_ref": _req_str(typed, "candidate_version_ref"),
        "candidate_digest": candidate_digest,
        "candidate_live_snapshot_version": registry_version,
        "candidate_scope_version": scope["scope_version"],
        "evidence_refs": list(_refs(typed, "evidence_refs")),
    }
    registration = {
        "intermediate_state_id": _uid("istate"),
        "environment_binding_digest": ctx["binding_digest"],
        "state_kind": "FADE_CONFIRMED_NOT_EXITED",
        "mainline_id": mainline_id,
        "identity_cycle_id": cycle_id,
        "origin_command_ref": ctx["command_id"],
        "origin_correction_command_ref": None,
        "lineage_root_command_ref": ctx["command_id"],
        "related_event_refs": [fade_event_id],
        "affected_consumer_scopes": [
            {"domain": d, "mainline_id": mainline_id,
             "identity_cycle_id": cycle_id}
            for d in _INTERMEDIATE_SCOPES["FADE_CONFIRMED_NOT_EXITED"]],
        "release_condition": "EXIT_LIVE_APPLIED",
        "created_at": ctx["cmd_applied_at"],
        "registration_digest": None,
    }
    registration["registration_digest"] = digest_of(
        "IntermediateStateRegistrationDigest", {
            "intermediate_state_id": (registration["intermediate_state_id"],),
        }) if False else sha256_hex(canonical_encode(_tuplify({
            k: v for k, v in registration.items()
            if k != "registration_digest"})))
    reg_body = {
        "record_kind": "INTERMEDIATE_STATE_REGISTRATION",
        "intermediate_state_id": registration["intermediate_state_id"],
        "state_kind": "FADE_CONFIRMED_NOT_EXITED",
        "mainline_id": mainline_id,
        "identity_cycle_id": cycle_id,
        "origin_command_ref": ctx["command_id"],
        "related_event_refs": [fade_event_id],
        "release_condition": "EXIT_LIVE_APPLIED",
    }
    return {
        "events": [
            ("FORMAL_FADE_CMD", ("FORMAL_FADE_CMD", (mainline_id,
                                                      cycle_id)),
             "FADE_CONFIRMATION_EVENT", "CREATE", body),
            ("FORMAL_FADE_CMD", ("FORMAL_FADE_CMD", (mainline_id,
                                                     cycle_id)),
             "INTERMEDIATE_STATE_REGISTRATION", "CREATE", reg_body),
        ],
        "effect_refs": [
            ("FADE_CONFIRMATION_EVENT", "FORMAL_FADE_CMD", fade_event_id,
             ("FORMAL_FADE_CMD", (mainline_id, cycle_id))),
            ("INTERMEDIATE_STATE_REGISTRATION", "FORMAL_FADE_CMD",
             registration["intermediate_state_id"],
             ("FORMAL_FADE_CMD", (mainline_id, cycle_id))),
        ],
        "bindings": (),
        "intermediates_add": [registration],
        "mainline_id": mainline_id, "cycle_id": cycle_id,
    }


def _plan_exit_live(ctx):
    typed, state = ctx["typed"], ctx["state"]
    mainline_id, registry = _live_registry(state, typed)
    cycle_id = registry["identity_cycle_id"]
    basis = _req_str(typed, "exit_basis_kind")
    if basis in ("REVOKE_MAINLINE", "DELIST_MAINLINE"):
        raise Slice2Blocked(
            "EXIT_BASIS_PERMANENTLY_BLOCKED",
            "SS2.7.2:REVOKE_MAINLINE / DELIST_MAINLINE exits are "
            "unreachable under V01b")
    if basis not in ("CONFIRMED_FORMAL_FADE", "OWNER_APPROVED_NON_FADE"):
        raise Slice2Blocked(
            "EXIT_BASIS_OUT_OF_SET", f"SS2.7.2:exit_basis_kind={basis}")
    related_fade = _opt_str(typed, "related_fade_event_ref")
    fade_body = state["fades"].get((mainline_id, cycle_id))
    if basis == "CONFIRMED_FORMAL_FADE":
        if fade_body is None or related_fade != fade_body["fade_event_id"]:
            raise Slice2Blocked(
                "RELATED_FADE_REF_INVALID",
                "SS2.7.2:a fade exit must reference the effective "
                "FormalFadeConfirmationEvent of the same cycle")
    elif related_fade is not None:
        raise Slice2Blocked(
            "RELATED_FADE_REF_FORBIDDEN",
            "SS2.7.2:OWNER_APPROVED_NON_FADE requires "
            "related_fade_event_ref None")
    p_active = _active_pool_segments(
        state, mainline_id=mainline_id, cycle_id=cycle_id)
    declared = typed.get("active_pool_segment_ids") or ()
    if isinstance(declared, str) or \
            not isinstance(declared, (tuple, list)):
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED",
            "SS2.11.1:active_pool_segment_ids")
    if {s["qualification_segment_id"] for s in p_active} != set(declared):
        raise Slice2Blocked(
            "ACTIVE_POOL_SET_MISMATCH",
            "SS2.13.2:the declared P_active set must equal the "
            "in-lock reduced active MAINLINE pool set")
    live_exit_event_id = _uid("lexit")
    exit_body = {
        "record_kind": "LIVE_EXIT_EVENT",
        "live_exit_event_id": live_exit_event_id,
        "mainline_id": mainline_id,
        "identity_cycle_id": cycle_id,
        "business_effective_date": ctx["business_date"],
        "exit_basis_kind": basis,
        "related_fade_event_ref": related_fade,
        "evidence_refs": list(_refs(typed, "evidence_refs")),
    }
    registry_body = dict(state["registry"][mainline_id])
    registry_body["is_live"] = False
    scope_body = dict(state["scopes"][mainline_id])
    events = [
        ("FORMAL_FADE_CMD", ("FORMAL_FADE_CMD", (mainline_id, cycle_id)),
         "LIVE_EXIT_EVENT", "CREATE", exit_body),
        ("REGISTRY_LIVE_IDENTITY", ("REGISTRY_LIVE_IDENTITY",
                                    (mainline_id,)),
         "REGISTRY_RECORD", "UPDATE", registry_body),
        ("LIVE_SCOPE", ("LIVE_SCOPE", (mainline_id,)),
         "SCOPE_RECORD", "UPDATE", scope_body),
    ]
    effect_refs = [
        ("LIVE_EXIT_EVENT", "FORMAL_FADE_CMD", live_exit_event_id,
         ("FORMAL_FADE_CMD", (mainline_id, cycle_id))),
        ("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY", mainline_id,
         ("REGISTRY_LIVE_IDENTITY", (mainline_id,))),
        ("SCOPE_RECORD", "LIVE_SCOPE", scope_body["scope_version"],
         ("LIVE_SCOPE", (mainline_id,))),
    ]
    plan = {"events": events, "effect_refs": effect_refs,
            "bindings": (), "mainline_id": mainline_id,
            "cycle_id": cycle_id, "intermediates_release": []}
    for registration in ctx["active_intermediates"]:
        if registration["state_kind"] == "FADE_CONFIRMED_NOT_EXITED" \
                and registration["mainline_id"] == mainline_id \
                and registration["identity_cycle_id"] == cycle_id:
            plan["intermediates_release"].append(
                (registration, "EXIT_LIVE_APPLIED"))
    if basis == "CONFIRMED_FORMAL_FADE":
        if p_active:
            registration = {
                "intermediate_state_id": _uid("istate"),
                "environment_binding_digest": ctx["binding_digest"],
                "state_kind": "LIVE_EXITED_POOL_PENDING",
                "mainline_id": mainline_id,
                "identity_cycle_id": cycle_id,
                "origin_command_ref": ctx["command_id"],
                "origin_correction_command_ref": None,
                "lineage_root_command_ref": ctx["command_id"],
                "related_event_refs": [live_exit_event_id],
                "affected_consumer_scopes": [
                    {"domain": d, "mainline_id": mainline_id,
                     "identity_cycle_id": cycle_id}
                    for d in _INTERMEDIATE_SCOPES[
                        "LIVE_EXITED_POOL_PENDING"]],
                "release_condition": "POOL_QUALIFICATIONS_RESOLVED",
                "created_at": ctx["cmd_applied_at"],
                "registration_digest": None,
            }
            registration["registration_digest"] = sha256_hex(
                canonical_encode(_tuplify({
                    k: v for k, v in registration.items()
                    if k != "registration_digest"})))
            reg_body = {
                "record_kind": "INTERMEDIATE_STATE_REGISTRATION",
                "intermediate_state_id":
                    registration["intermediate_state_id"],
                "state_kind": "LIVE_EXITED_POOL_PENDING",
                "mainline_id": mainline_id,
                "identity_cycle_id": cycle_id,
                "origin_command_ref": ctx["command_id"],
                "related_event_refs": [live_exit_event_id],
                "release_condition": "POOL_QUALIFICATIONS_RESOLVED",
            }
            events.append((
                "FORMAL_FADE_CMD",
                ("FORMAL_FADE_CMD", (mainline_id, cycle_id)),
                "INTERMEDIATE_STATE_REGISTRATION", "CREATE", reg_body))
            effect_refs.append((
                "INTERMEDIATE_STATE_REGISTRATION", "FORMAL_FADE_CMD",
                registration["intermediate_state_id"],
                ("FORMAL_FADE_CMD", (mainline_id, cycle_id))))
            plan["intermediates_add"] = [registration]
    else:
        plan["projections_delete"] = [
            s["qualification_segment_id"] for s in p_active]
        for segment in p_active:
            pool_exit_id = _uid("pexit")
            pool_body = {
                "record_kind": "POOL_EXIT_EVENT",
                "pool_exit_event_id": pool_exit_id,
                "qualification_segment_id":
                    segment["qualification_segment_id"],
                "stock_id": segment["stock_id"],
                "domain_type": segment["domain_type"],
                "domain_id": segment["domain_id"],
                "path_id": segment["path_id"],
                "exit_trade_date": ctx["business_date"],
                "exit_reason": "EXIT_MAINLINE_NON_FADE_LIVE_EXIT",
                "related_fade_event_ref": None,
                "related_live_exit_event_ref": live_exit_event_id,
                "correction_ref": None,
            }
            events.append((
                "ACTIVE_POOL_T_MINUS_1",
                ("ACTIVE_POOL_T_MINUS_1",
                 (segment["stock_id"], segment["domain_type"],
                  segment["domain_id"], segment["path_id"])),
                "POOL_EXIT_EVENT", "CREATE", pool_body))
            effect_refs.append((
                "POOL_EXIT_EVENT", "ACTIVE_POOL_T_MINUS_1", pool_exit_id,
                ("ACTIVE_POOL_T_MINUS_1",
                 (segment["stock_id"], segment["domain_type"],
                  segment["domain_id"], segment["path_id"]))))
    return plan


def _plan_annotate(ctx):
    typed, state = ctx["typed"], ctx["state"]
    mainline_id, registry = _live_registry(state, typed)
    cycle_id = registry["identity_cycle_id"]
    if typed.get("annotation_kind") != "OBSERVATION":
        raise Slice2Blocked(
            "ANNOTATION_KIND_OUT_OF_SET",
            "SS2.8.1:the first period allows OBSERVATION only")
    if (mainline_id, cycle_id) in state["annotations"]:
        raise Slice2Blocked(
            "ANNOTATION_ALREADY_PRESENT",
            "SS2.8.1:a second OBSERVATION annotation for one cycle "
            "is BLOCKED")
    annotation_id = _uid("annot")
    body = {
        "record_kind": "MAINLINE_ANNOTATION",
        "annotation_id": annotation_id,
        "mainline_id": mainline_id,
        "identity_cycle_id": cycle_id,
        "annotation_kind": "OBSERVATION",
        "business_effective_date": ctx["business_date"],
        "evidence_refs": list(_refs(typed, "evidence_refs")),
        "proposal_ref": _req_str(typed, "proposal_ref"),
        "proposal_digest": _req_str(typed, "proposal_digest"),
    }
    if len(body["proposal_digest"]) != 64:
        raise Slice2Blocked(
            "PROPOSAL_DIGEST_MALFORMED",
            "SS2.8.1:proposal_digest must be 64 hex")
    return {
        "events": [
            ("FORMAL_ANNOTATION", ("FORMAL_ANNOTATION", (mainline_id,
                                                         cycle_id)),
             "MAINLINE_ANNOTATION", "CREATE", body)],
        "effect_refs": [
            ("MAINLINE_ANNOTATION", "FORMAL_ANNOTATION", annotation_id,
             ("FORMAL_ANNOTATION", (mainline_id, cycle_id)))],
        "bindings": (), "mainline_id": mainline_id,
        "cycle_id": cycle_id,
    }


def _plan_role(ctx):
    typed, state = ctx["typed"], ctx["state"]
    kind = ctx["command_kind"]
    mainline_id, registry = _live_registry(state, typed)
    cycle_id = registry["identity_cycle_id"]
    role_type = _req_str(typed, "role_type")
    if role_type == "FORMAL_ZHONGJUN":
        raise Slice2Blocked(
            "UB04_ZHONGJUN_BLOCKED",
            "SS2.9.4:FORMAL_ZHONGJUN cardinality is unresolved "
            "(UB-04); all four role commands stay BLOCKED")
    if role_type != "FORMAL_LEADER":
        raise Slice2Blocked(
            "ROLE_TYPE_OUT_OF_SET", f"SS2.9.1:role_type={role_type}")
    scope = state["scopes"].get(mainline_id)
    if scope is None:
        raise Slice2Blocked(
            "COMPANION_SCOPE_MISSING",
            "SS2.9:no companion SCOPE_RECORD for the role target")
    business_date = ctx["business_date"]
    applied_iso = ctx["cmd_applied_at"].isoformat()
    active = _active_tenure(state, mainline_id, cycle_id, role_type)
    change_kind = {
        "APPOINT_ROLE": "APPOINT", "REPLACE_ROLE": "REPLACE",
        "REVOKE_ROLE": "REVOKE", "NORMAL_END_ROLE": "NORMAL_END",
    }[kind]
    events, effect_refs = [], []
    slot_key = ("SAME_DAY_ROLE_AS_OF_T", (mainline_id, cycle_id, role_type))

    def _tenure_body(record_id, stock_id, valid_from, valid_to,
                     revoked_date=None, revoked_at=None,
                     ended_date=None, ended_at=None):
        return {
            "record_kind": "ROLE_TENURE",
            "role_record_id": record_id,
            "mainline_id": mainline_id,
            "identity_cycle_id": cycle_id,
            "role_type": role_type,
            "stock_id": stock_id,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "effective_from": valid_from,
            "revoked_or_replaced_trade_date": revoked_date,
            "revoked_cmd_applied_at": revoked_at,
            "ended_trade_date": ended_date,
            "ended_cmd_applied_at": ended_at,
        }

    def _change_body(change_id, old_stock, new_stock, old_id, new_id,
                     valid_from, valid_to, revoked_date=None,
                     revoked_at=None, ended_date=None, ended_at=None):
        return {
            "record_kind": "ROLE_CHANGE_EVENT",
            "role_change_event_id": change_id,
            "change_kind": change_kind,
            "mainline_id": mainline_id,
            "identity_cycle_id": cycle_id,
            "role_type": role_type,
            "old_stock_id": old_stock,
            "new_stock_id": new_stock,
            "old_role_record_id": old_id,
            "new_role_record_id": new_id,
            "business_effective_date": business_date,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "revoked_or_replaced_trade_date": revoked_date,
            "revoked_cmd_applied_at": revoked_at,
            "ended_trade_date": ended_date,
            "ended_cmd_applied_at": ended_at,
            "evidence_refs": list(_refs(typed, "evidence_refs")),
        }

    if kind == "APPOINT_ROLE":
        if active is not None:
            raise Slice2Blocked(
                "ROLE_SLOT_OCCUPIED",
                "SS2.9.4:an active tenure already fills this slot")
        history = [b for b in state["tenure_versions"]
                   if b["mainline_id"] == mainline_id
                   and b["identity_cycle_id"] == cycle_id
                   and b["role_type"] == role_type]
        if history:
            raise Slice2Blocked(
                "UB11_REAPPOINT_BLOCKED",
                "SS2.9.4:same-cycle reappointment stays BLOCKED "
                "(UB-11); replacement must use REPLACE_ROLE")
        if typed.get("previous_tenure_id") is not None:
            raise Slice2Blocked(
                "UB11_REAPPOINT_BLOCKED",
                "SS2.9.4:previous_tenure_id names a prior tenure; "
                "first-period reappointment is BLOCKED (UB-11)")
        new_stock = _req_str(typed, "new_stock_id")
        if new_stock not in scope["member_stock_ids"]:
            raise Slice2Blocked(
                "NEW_STOCK_NOT_IN_SCOPE",
                "SS2.9.4:APPOINT new_stock_id must be a member of "
                "the current verified Scope")
        record_id = _uid("role")
        change_id = _uid("rchg")
        tenure = _tenure_body(record_id, new_stock, business_date, None)
        change = _change_body(
            change_id, None, new_stock, None, record_id,
            business_date, None)
        events = [
            ("SAME_DAY_ROLE_AS_OF_T", slot_key, "ROLE_TENURE", "CREATE",
             tenure),
            ("SAME_DAY_ROLE_AS_OF_T", slot_key, "ROLE_CHANGE_EVENT",
             "CREATE", change),
        ]
        effect_refs = [
            ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T", record_id, slot_key),
            ("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T", change_id,
             slot_key),
        ]
    elif kind == "REPLACE_ROLE":
        if active is None:
            raise Slice2Blocked(
                "ROLE_SLOT_EMPTY",
                "SS2.9.2:REPLACE requires an active tenure")
        if _opt_str(typed, "old_role_record_id") != \
                active["role_record_id"]:
            raise Slice2Blocked(
                "OLD_TENURE_MISMATCH",
                "SS2.9.2:old_role_record_id must name the active "
                "tenure of the slot")
        new_stock = _req_str(typed, "new_stock_id")
        if new_stock == active["stock_id"]:
            raise Slice2Blocked(
                "REPLACE_SAME_STOCK",
                "SS2.9.2:REPLACE new_stock_id must differ from "
                "old_stock_id")
        if new_stock not in scope["member_stock_ids"]:
            raise Slice2Blocked(
                "NEW_STOCK_NOT_IN_SCOPE",
                "SS2.9.4:REPLACE new_stock_id must be a member of "
                "the current verified Scope")
        if not business_date > active["valid_from"]:
            raise Slice2Blocked(
                "REPLACE_DATE_NOT_AFTER_VALID_FROM",
                "SS2.9.3:REPLACE business_effective_date must be "
                "strictly after the old tenure valid_from")
        prev_day = _opt_str(typed, "prev_trading_day")
        if prev_day is None:
            raise Slice2Blocked(
                "CALENDAR_REF_MISSING",
                "SS2.9.3:prev_trading_day comes from the pinned M01 "
                "read_calendar reference; unsupplied it is BLOCKED, "
                "never derived from natural days")
        if not prev_day < business_date:
            raise Slice2Blocked(
                "PREV_TRADING_DAY_INVALID",
                "SS2.9.3:prev_trading_day must precede the business "
                "effective date")
        record_id = _uid("role")
        change_id = _uid("rchg")
        ended_old = _tenure_body(
            active["role_record_id"], active["stock_id"],
            active["valid_from"], prev_day,
            revoked_date=business_date, revoked_at=applied_iso)
        new_tenure = _tenure_body(record_id, new_stock, business_date,
                                  None)
        change = _change_body(
            change_id, active["stock_id"], new_stock,
            active["role_record_id"], record_id, business_date,
            prev_day, revoked_date=business_date,
            revoked_at=applied_iso)
        events = [
            ("SAME_DAY_ROLE_AS_OF_T", slot_key, "ROLE_TENURE", "UPDATE",
             ended_old),
            ("SAME_DAY_ROLE_AS_OF_T", slot_key, "ROLE_TENURE", "CREATE",
             new_tenure),
            ("SAME_DAY_ROLE_AS_OF_T", slot_key, "ROLE_CHANGE_EVENT",
             "CREATE", change),
        ]
        effect_refs = [
            ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T",
             active["role_record_id"], slot_key),
            ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T", record_id,
             slot_key),
            ("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T", change_id,
             slot_key),
        ]
    else:  # REVOKE_ROLE / NORMAL_END_ROLE
        if active is None:
            raise Slice2Blocked(
                "ROLE_SLOT_EMPTY",
                f"SS2.9.2:{change_kind} requires an active tenure")
        if _opt_str(typed, "old_role_record_id") != \
                active["role_record_id"]:
            raise Slice2Blocked(
                "OLD_TENURE_MISMATCH",
                "SS2.9.2:old_role_record_id must name the active "
                "tenure of the slot")
        if business_date < active["valid_from"]:
            raise Slice2Blocked(
                "END_DATE_BEFORE_VALID_FROM",
                "SS2.9.3:the ending business date must be >= the "
                "tenure valid_from")
        change_id = _uid("rchg")
        if kind == "REVOKE_ROLE":
            ended = _tenure_body(
                active["role_record_id"], active["stock_id"],
                active["valid_from"], business_date,
                revoked_date=business_date, revoked_at=applied_iso)
            change = _change_body(
                change_id, active["stock_id"], None,
                active["role_record_id"], None, None, business_date,
                revoked_date=business_date, revoked_at=applied_iso)
        else:
            ended = _tenure_body(
                active["role_record_id"], active["stock_id"],
                active["valid_from"], business_date,
                ended_date=business_date, ended_at=applied_iso)
            change = _change_body(
                change_id, active["stock_id"], None,
                active["role_record_id"], None, None, business_date,
                ended_date=business_date, ended_at=applied_iso)
        events = [
            ("SAME_DAY_ROLE_AS_OF_T", slot_key, "ROLE_TENURE", "UPDATE",
             ended),
            ("SAME_DAY_ROLE_AS_OF_T", slot_key, "ROLE_CHANGE_EVENT",
             "CREATE", change),
        ]
        effect_refs = [
            ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T",
             active["role_record_id"], slot_key),
            ("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T", change_id,
             slot_key),
        ]
    return {"events": events, "effect_refs": effect_refs,
            "bindings": (), "mainline_id": mainline_id,
            "cycle_id": cycle_id}


def _plan_pool(ctx):
    typed, state = ctx["typed"], ctx["state"]
    kind = ctx["command_kind"]
    if kind == "ADMIT_POOL_QUALIFICATION":
        domain_type = _req_str(typed, "domain_type")
        if domain_type == "INDEPENDENT_TWO_BOARD":
            raise Slice2Blocked(
                "UB15_INDEPENDENT_TWO_BOARD_BLOCKED",
                "SS2.10.2:the independent two-board admission entry "
                "stays BLOCKED until the M11 proposal form is "
                "designed and frozen (UB-15)")
        if domain_type != "MAINLINE":
            raise Slice2Blocked(
                "DOMAIN_TYPE_OUT_OF_SET",
                f"SS2.10.1:domain_type={domain_type}")
        mainline_id = _req_str(typed, "domain_id")
        registry = state["registry"].get(mainline_id)
        if registry is None or registry["is_live"] is not True:
            raise Slice2Blocked(
                "TARGET_MAINLINE_NOT_LIVE",
                "SS2.10.2:MAINLINE admission pre-state requires a "
                "Live mainline (layer-3 guard)")
        cycle_id = registry["identity_cycle_id"]
        if _opt_str(typed, "identity_cycle_id") != cycle_id:
            raise Slice2Blocked(
                "IDENTITY_CYCLE_MISMATCH",
                "SS2.10.2:identity_cycle_id must equal the current "
                "Live cycle")
        scope = state["scopes"].get(mainline_id)
        if scope is None or _req_str(typed, "scope_version_ref") != \
                scope["scope_version"]:
            raise Slice2Blocked(
                "SCOPE_VERSION_REF_MISMATCH",
                "SS2.10.2:scope_version_ref must equal the companion "
                "ScopeRecord.scope_version")
        stock_id = _req_str(typed, "stock_id")
        if stock_id not in scope["member_stock_ids"]:
            raise Slice2Blocked(
                "STOCK_NOT_IN_SCOPE",
                "SS2.10.2:MAINLINE admission requires the stock in "
                "the current Scope member set (layer-3 guard)")
        path_id = _req_str(typed, "path_id")
        if path_id not in ("PATH_GENE", "PATH_STRONG_TREND",
                           "PATH_ZHONGJUN"):
            raise Slice2Blocked(
                "PATH_ID_OUT_OF_SET", f"SS2.10.1:path_id={path_id}")
        key = (stock_id, domain_type, mainline_id, path_id)
        for segment in _active_pool_segments(state):
            if (segment["stock_id"], segment["domain_type"],
                    segment["domain_id"], segment["path_id"]) == key:
                raise Slice2Blocked(
                    "POOL_SEGMENT_ALREADY_ACTIVE",
                    "SS2.10.2:one active segment per QualificationKey")
        previous_id = None
        exited = [b for b in state["pool_segments"].values()
                  if (b["stock_id"], b["domain_type"], b["domain_id"],
                      b["path_id"]) == key
                  and b["qualification_segment_id"] in state["pool_exits"]]
        if exited:
            previous_id = sorted(
                exited, key=lambda b: b["entry_trade_date"])[-1][
                    "qualification_segment_id"]
        segment_id = _uid("qseg")
        registry_version = ctx["latest_snapshot_version"](
            "REGISTRY_LIVE_IDENTITY")
        if registry_version is None or \
                _req_str(typed, "registry_identity_ref") != \
                registry_version:
            raise Slice2Blocked(
                "REGISTRY_IDENTITY_REF_MISMATCH",
                "SS2.10.2:registry_identity_ref must equal the "
                "admission-time companion identity snapshot version")
        body = {
            "record_kind": "POOL_QUALIFICATION_RECORD",
            "qualification_segment_id": segment_id,
            "previous_qualification_segment_id": previous_id,
            "stock_id": stock_id,
            "domain_type": domain_type,
            "domain_id": mainline_id,
            "path_id": path_id,
            "entry_trade_date": ctx["business_date"],
            "admitted_trade_date": ctx["business_date"],
            "origin_attribution": _req_str(typed, "origin_attribution"),
            "related_observation_ref": None,
            "scope_version_ref": scope["scope_version"],
            "identity_cycle_id": cycle_id,
            "registry_identity_ref": registry_version,
            "is_effective": True,
        }
        object_key = ("ACTIVE_POOL_T_MINUS_1", key)
        return {
            "events": [("ACTIVE_POOL_T_MINUS_1", object_key,
                        "POOL_QUALIFICATION_RECORD", "CREATE", body)],
            "effect_refs": [("POOL_QUALIFICATION_RECORD",
                             "ACTIVE_POOL_T_MINUS_1", segment_id,
                             object_key)],
            "bindings": (("qualification_segment_id", segment_id),),
            "projections_add": [body],
            "mainline_id": mainline_id, "cycle_id": cycle_id,
        }
    # EXIT_POOL_QUALIFICATION
    segment_id = _req_str(typed, "target_qualification_segment_id")
    segment = state["pool_segments"].get(segment_id)
    if segment is None or segment_id in state["pool_exits"]:
        raise Slice2Blocked(
            "POOL_SEGMENT_NOT_ACTIVE",
            "SS2.10.3:the exit target must be the current active "
            "segment; a repeated exit is BLOCKED")
    if segment["domain_type"] == "INDEPENDENT_TWO_BOARD":
        raise Slice2Blocked(
            "UB15_INDEPENDENT_TWO_BOARD_BLOCKED",
            "SS2.10.4:independent two-board exits are NOT_COVERED "
            "in the first period (UB-15 / UB-13)")
    key = (segment["stock_id"], segment["domain_type"],
           segment["domain_id"], segment["path_id"])
    declared_key = (_req_str(typed, "stock_id"),
                    _req_str(typed, "domain_type"),
                    _req_str(typed, "domain_id"),
                    _req_str(typed, "path_id"))
    if declared_key != key:
        raise Slice2Blocked(
            "QUALIFICATION_KEY_MISMATCH",
            "SS2.10.3:the exit QualificationKey must exactly equal "
            "the segment key")
    reason = _req_str(typed, "exit_reason")
    if reason == "CORRECTION":
        raise Slice2Blocked(
            "EXIT_REASON_CORRECTION_FORBIDDEN",
            "SS2.10.3:CORRECTION exits belong to "
            "CORRECT_FORMAL_HISTORY only")
    if reason == "EXIT_MAINLINE_NON_FADE_LIVE_EXIT":
        raise Slice2Blocked(
            "EXIT_REASON_NON_FADE_RESERVED",
            "SS2.10.3:EXIT_MAINLINE_NON_FADE_LIVE_EXIT is produced "
            "only inside an EXIT_LIVE(OWNER_APPROVED_NON_FADE) "
            "transaction (UB-14)")
    if reason not in _POOL_EXIT_REASONS_STANDALONE:
        raise Slice2Blocked(
            "EXIT_REASON_OUT_OF_SET",
            f"SS2.10.3:exit_reason={reason} is not a formal exit "
            "reason (research suggestions are BLOCKED)")
    related_fade = _opt_str(typed, "related_fade_event_ref")
    if reason in _POOL_EXIT_REASONS_FADE:
        fade_body = state["fades"].get(
            (segment["domain_id"], segment["identity_cycle_id"]))
        if fade_body is None or related_fade != fade_body["fade_event_id"]:
            raise Slice2Blocked(
                "RELATED_FADE_REF_INVALID",
                "SS2.10.3:fade-related exits must reference the "
                "effective fade event of the segment cycle")
    elif related_fade is not None:
        raise Slice2Blocked(
            "RELATED_FADE_REF_FORBIDDEN",
            "SS2.10.3:non-fade exit reasons require "
            "related_fade_event_ref None")
    if ctx["business_date"] < segment["entry_trade_date"]:
        raise Slice2Blocked(
            "EXIT_DATE_BEFORE_ENTRY",
            "SS2.10.3:exit_trade_date must be >= entry_trade_date")
    pool_exit_id = _uid("pexit")
    body = {
        "record_kind": "POOL_EXIT_EVENT",
        "pool_exit_event_id": pool_exit_id,
        "qualification_segment_id": segment_id,
        "stock_id": segment["stock_id"],
        "domain_type": segment["domain_type"],
        "domain_id": segment["domain_id"],
        "path_id": segment["path_id"],
        "exit_trade_date": ctx["business_date"],
        "exit_reason": reason,
        "related_fade_event_ref": related_fade,
        "related_live_exit_event_ref": None,
        "correction_ref": None,
    }
    object_key = ("ACTIVE_POOL_T_MINUS_1", key)
    plan = {
        "events": [("ACTIVE_POOL_T_MINUS_1", object_key,
                    "POOL_EXIT_EVENT", "CREATE", body)],
        "effect_refs": [("POOL_EXIT_EVENT", "ACTIVE_POOL_T_MINUS_1",
                         pool_exit_id, object_key)],
        "bindings": (),
        "projections_delete": [segment_id],
        "mainline_id": segment["domain_id"],
        "cycle_id": segment["identity_cycle_id"],
    }
    remaining = [s for s in _active_pool_segments(
        state, mainline_id=segment["domain_id"],
        cycle_id=segment["identity_cycle_id"])
        if s["qualification_segment_id"] != segment_id]
    if not remaining:
        plan["release_pending_for"] = (
            segment["domain_id"], segment["identity_cycle_id"])
    return plan


_PLANNERS = {
    "ESTABLISH_MAINLINE": _plan_establish,
    "RESTART_MAINLINE": _plan_restart,
    "CONFIRM_FADE": _plan_confirm_fade,
    "EXIT_LIVE": _plan_exit_live,
    "ANNOTATE_MAINLINE": _plan_annotate,
    "APPOINT_ROLE": _plan_role,
    "REPLACE_ROLE": _plan_role,
    "REVOKE_ROLE": _plan_role,
    "NORMAL_END_ROLE": _plan_role,
    "ADMIT_POOL_QUALIFICATION": _plan_pool,
    "EXIT_POOL_QUALIFICATION": _plan_pool,
}


# ---------------------------------------------------------------------------
# Snapshot production (SS5.6 / SS6.11) and the main write set (SS7.2).
# ---------------------------------------------------------------------------


def _records_for_domain(state, domain, business_date):
    if domain == "REGISTRY_LIVE_IDENTITY":
        return [state["registry"][k] for k in sorted(state["registry"])]
    if domain == "LIVE_SCOPE":
        return [state["scopes"][k] for k in sorted(state["scopes"])]
    if domain == "FORMAL_FADE_CMD":
        records = list(state["fades"].values()) + \
            list(state["exits"].values())
        return sorted(records, key=lambda b: (
            b["mainline_id"], b["identity_cycle_id"], b["record_kind"]))
    if domain == "FORMAL_ANNOTATION":
        live_cycles = {
            (mid, body["identity_cycle_id"])
            for mid, body in state["registry"].items()
            if body["is_live"] is True}
        return [body for key, body in sorted(state["annotations"].items())
                if key in live_cycles]
    if domain == "SAME_DAY_ROLE_AS_OF_T":
        return [b for b in state["change_events"]
                if b["business_effective_date"] == business_date]
    raise CmdContractError(
        f"no slice-2 snapshot record reduction for domain {domain}")


def _record_object_key(body):
    kind = body["record_kind"]
    if kind in ("REGISTRY_RECORD", "SCOPE_RECORD"):
        return (body["mainline_id"],)
    if kind in ("FADE_CONFIRMATION_EVENT", "LIVE_EXIT_EVENT",
                "MAINLINE_ANNOTATION"):
        return (body["mainline_id"], body["identity_cycle_id"])
    if kind == "ROLE_CHANGE_EVENT":
        return (body["mainline_id"], body["identity_cycle_id"],
                body["role_type"])
    return (body.get("mainline_id"),)


def _envelope_digest(domain, version, trade_date, basis, records,
                     coverage):
    return sha256_hex(canonical_encode((
        domain, version, trade_date, basis, _tuplify(records),
        _tuplify(coverage))))


def _produce_snapshot(store, binding, *, domain, records, trade_date,
                      ledger_as_of, command_id, production_kind):
    existing = store.fetch_rows(
        "snapshot_version_registry",
        {"environment_binding_digest": binding.binding_digest,
         "snapshot_domain": domain})
    revision = len(existing) + 1
    version = f"{domain}:v{revision}"
    basis = SNAPSHOT_AS_OF_BASIS[domain]
    coverage = [
        {"object_key": list(_record_object_key(b)),
         "coverage_state": "VERIFIED_PRESENT"} for b in records]
    content_digest = _envelope_digest(
        domain, version, trade_date, basis, records, coverage)
    envelope = {
        "snapshot_domain": domain,
        "snapshot_version": version,
        "revision": revision,
        "trade_date": trade_date,
        "ledger_as_of": ledger_as_of.isoformat(),
        "snapshot_as_of_basis": basis,
        "origin_kind": production_kind,
        "records": records,
        "coverage_items": coverage,
        "is_verified_legal_empty": len(records) == 0,
        "content_digest": content_digest,
    }
    store.insert_row("formal_history_snapshot", {
        "environment_binding_digest": binding.binding_digest,
        "snapshot_domain": domain,
        "snapshot_version": version,
        "content_digest": content_digest,
        "snapshot": envelope,
    })
    store.insert_row("snapshot_version_registry", {
        "environment_binding_digest": binding.binding_digest,
        "snapshot_domain": domain,
        "snapshot_version": version,
        "revision": revision,
        "registration_digest": sha256_hex(canonical_encode((
            binding.binding_digest, domain, version, revision))),
    })
    store.insert_row("snapshot_production_registration", {
        "production_id": _uid("prod"),
        "command_id": command_id,
        "environment_binding_digest": binding.binding_digest,
        "snapshot_domain": domain,
        "snapshot_version": version,
        "production_kind": production_kind,
        "cmd_applied_at": ledger_as_of,
        "production_digest": sha256_hex(canonical_encode((
            command_id, domain, version, content_digest))),
    })
    return version, content_digest, envelope


def _latest_snapshot_version(store, binding_digest, domain):
    rows = store.fetch_rows(
        "snapshot_version_registry",
        {"environment_binding_digest": binding_digest,
         "snapshot_domain": domain})
    if not rows:
        return None
    return sorted(rows, key=lambda r: r["revision"])[-1][
        "snapshot_version"]


def _emit_event(store, binding, executor, *, command_id, domain,
                object_key, event_kind, mutation, body, cmd_applied_at):
    fields = {
        "cmd_applied_at": cmd_applied_at,
        "command_group_id": None,
        "command_id": command_id,
        "domain_event_id": _uid("dev"),
        "environment_binding": binding,
        "event_body": _body_tuple(body),
        "event_kind": event_kind,
        "event_mutation_kind": mutation,
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": executor["principal_kind"],
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "group_execution_order": 0,
        "object_key": object_key,
        "snapshot_domain": domain,
    }
    row = {
        "domain_event_id": fields["domain_event_id"],
        "command_id": command_id,
        "command_group_id": None,
        "snapshot_domain": domain,
        "object_key": [object_key[0], list(object_key[1])],
        "event_kind": event_kind,
        "event_mutation_kind": mutation,
        "event_body": body,
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": cmd_applied_at,
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": executor["principal_kind"],
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "group_execution_order": 0,
        "event_digest": digest_of("DomainEventLedger", fields),
    }
    store.insert_row("domain_event_ledger", row)
    return row["domain_event_id"]


def _release_intermediate(store, binding, *, registration,
                          condition, command_id, cmd_applied_at):
    if registration["release_condition"] != condition:
        raise CmdContractError(
            "intermediate release condition does not equal the "
            "registered release_condition (SS2.13.2)")
    row = {
        "release_event_id": _uid("rel"),
        "environment_binding_digest": binding.binding_digest,
        "intermediate_state_ref": registration["intermediate_state_id"],
        "release_command_ref": command_id,
        "release_condition_met": condition,
        "released_at": cmd_applied_at,
        "release_digest": None,
    }
    row["release_digest"] = sha256_hex(canonical_encode(_tuplify({
        k: v for k, v in row.items() if k != "release_digest"})))
    store.insert_row("intermediate_state_release_event", row)
    return row


def apply_write_set(service, *, draft, approval, executor) -> dict:
    """SS7.3 main-transaction write set.  Runs inside the caller's
    environment-lock transaction; Slice2Blocked raised during the
    validation phase (before the attempt is registered) is finalised
    by the caller, everything after attempt registration either
    commits whole or rolls back whole."""
    store = service._store
    binding = service._binding
    kind = draft["command_kind"]
    payload_fields = draft["payload"]
    typed = _payload_mapping(payload_fields.get("typed_payload") or ())
    # SS2.11.1: W_lock recomputation must equal the draft's frozen
    # spec set exactly -- less or more is BLOCKED.
    draft_specs_raw = payload_fields.get("expected_effect_specs") or []
    if not draft_specs_raw:
        raise Slice2Blocked(
            "SPEC_DERIVATION_MISSING",
            "SS2.11.1:the draft carries no frozen expected_effect_"
            "specs; the write set cannot bind W_lock to W_draft")
    try:
        draft_sig = tuple(
            (str(s[0]), str(s[1]), int(s[2])) for s in draft_specs_raw)
    except (TypeError, ValueError, IndexError) as exc:
        raise Slice2Blocked(
            "SPEC_DERIVATION_MALFORMED",
            f"SS2.11.1:expected_effect_specs shape: {exc}")
    lock_sig = spec_signature(kind, typed)
    if draft_sig != lock_sig:
        raise Slice2Blocked(
            "SPEC_DERIVATION_MISMATCH",
            f"SS2.11.1:W_lock {lock_sig} != W_draft {draft_sig}")
    cmd_applied_at = _db_now(store)
    business_date = payload_fields["business_effective_date"]
    if isinstance(business_date, datetime):
        business_date = business_date.date().isoformat()
    state = _reduce(store, binding.binding_digest)
    ctx = {
        "store": store, "binding_digest": binding.binding_digest,
        "typed": typed, "state": state,
        "business_date": business_date,
        "cmd_applied_at": cmd_applied_at,
        "command_id": draft["command_id"],
        "command_kind": kind,
        "active_intermediates": _active_intermediates(
            store, binding.binding_digest),
        "latest_snapshot_version": lambda domain:
            _latest_snapshot_version(store, binding.binding_digest,
                                     domain),
    }
    plan = _PLANNERS[kind](ctx)
    # EXIT_POOL release leg (SS2.13.2 item 2): when the last active
    # segment of an exited cycle leaves, the pending state releases
    # in the same transaction.
    if plan.get("release_pending_for"):
        mid, cyc = plan["release_pending_for"]
        plan.setdefault("intermediates_release", [])
        for registration in ctx["active_intermediates"]:
            if registration["state_kind"] == \
                    "LIVE_EXITED_POOL_PENDING" and \
                    registration["mainline_id"] == mid and \
                    registration["identity_cycle_id"] == cyc:
                plan["intermediates_release"].append(
                    (registration, "POOL_QUALIFICATIONS_RESOLVED"))
    attempt = service._register_attempt(
        draft=draft, approval=approval, executor=executor)
    event_ids = []
    for domain, object_key, event_kind, mutation, body in \
            plan["events"]:
        event_ids.append(_emit_event(
            store, binding, executor, command_id=draft["command_id"],
            domain=domain, object_key=object_key,
            event_kind=event_kind, mutation=mutation, body=body,
            cmd_applied_at=cmd_applied_at))
    for registration in plan.get("intermediates_add", []):
        store.insert_row("intermediate_state_registration", registration)
    for registration, condition in plan.get("intermediates_release", []):
        _release_intermediate(
            store, binding, registration=registration,
            condition=condition, command_id=draft["command_id"],
            cmd_applied_at=cmd_applied_at)
    for body in plan.get("projections_add", []):
        store.insert_row("active_pool_segment_projection", {
            "projection_id": _uid("proj"),
            "environment_binding_digest": binding.binding_digest,
            "qualification_segment_id": body["qualification_segment_id"],
            "stock_id": body["stock_id"],
            "domain_type": body["domain_type"],
            "domain_id": body["domain_id"],
            "path_id": body["path_id"],
            "identity_cycle_id": body["identity_cycle_id"],
            "scope_version_ref": body["scope_version_ref"],
            "entry_trade_date": body["entry_trade_date"],
            "segment_payload": body,
            "projected_at": cmd_applied_at,
            "projection_digest": sha256_hex(canonical_encode(
                _tuplify(body))),
        })
    for segment_id in plan.get("projections_delete", []):
        with store._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'DELETE FROM {store._table("active_pool_segment_projection")} '
                    "WHERE qualification_segment_id = %s",
                    (segment_id,))
    # SS7.2 produced sections, built from the post-write reduction.
    row54 = service._section54_for_draft(payload_fields)
    state_after = _reduce(store, binding.binding_digest)
    produced_refs = []
    snapshot_digests = {}
    for domain in row54.produced_snapshot_domains:
        records = _records_for_domain(state_after, domain, business_date)
        version, content_digest, _envelope = _produce_snapshot(
            store, binding, domain=domain, records=records,
            trade_date=business_date, ledger_as_of=cmd_applied_at,
            command_id=draft["command_id"],
            production_kind="COMMAND")
        produced_refs.append((domain, version))
        snapshot_digests[domain] = content_digest
    companion_bindings = tuple(
        (domain, _latest_snapshot_version(
            store, binding.binding_digest, domain))
        for domain in row54.carried_companion_domains)
    # SS7.5 in-transaction readback: re-read every produced section
    # and recompute its digest from the persisted envelope; any
    # divergence rolls the whole transaction back.
    checklist = []
    for domain, version in produced_refs:
        stored = store.fetch_one(
            "formal_history_snapshot",
            {"environment_binding_digest": binding.binding_digest,
             "snapshot_domain": domain, "snapshot_version": version})
        if stored is None:
            raise CmdContractError(
                f"SS7.5 readback: produced snapshot {domain} "
                f"{version} missing in-transaction")
        envelope = stored["snapshot"]
        recomputed = _envelope_digest(
            domain, version, envelope["trade_date"],
            envelope["snapshot_as_of_basis"], envelope["records"],
            envelope["coverage_items"])
        if recomputed != stored["content_digest"] or \
                recomputed != snapshot_digests[domain]:
            raise CmdContractError(
                f"SS7.5 readback: content digest divergence for "
                f"{domain} {version}; whole write set rolls back")
        checklist.append((domain, version, recomputed))
    checklist_digest = sha256_hex(canonical_encode(tuple(checklist)))
    effect_refs = tuple(plan["effect_refs"])
    approved_snapshot = tuple(
        (obj_kind, domain, ordinal, object_id)
        for ordinal, (obj_kind, domain, object_id, _key)
        in enumerate(effect_refs))
    approved_snapshot_digest = sha256_hex(
        canonical_encode(approved_snapshot))
    publication_set_id = _uid("pubset")
    pub_fields = {
        "cmd_applied_at": cmd_applied_at,
        "command_group_id": None,
        "command_ids": (draft["command_id"],),
        "companion_bindings": companion_bindings,
        "environment_binding": binding,
        "ledger_event_refs": tuple(event_ids),
        "produced_snapshot_refs": tuple(produced_refs),
        "publication_set_id": publication_set_id,
    }
    store.insert_row("publication_set", {
        "publication_set_id": publication_set_id,
        "command_group_id": None,
        "command_ids": [draft["command_id"]],
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": cmd_applied_at,
        "row_payload": {
            "companion_bindings": [list(b) for b in companion_bindings],
            "ledger_event_refs": list(event_ids),
            "produced_snapshot_refs": [list(r) for r in produced_refs],
        },
        "publication_digest": digest_of("PublicationSet", pub_fields),
    })
    manifest_id = _uid("mfst")
    manifest_payload = {
        "command_id": draft["command_id"],
        "command_kind": kind,
        "trade_date": business_date,
        "domain_set": [d for d, _v in produced_refs],
        "produced_snapshot_refs": [list(r) for r in produced_refs],
        "ledger_event_refs": list(event_ids),
        "formal_judgment": "NOT_RUN",
    }
    store.insert_row("cmd_manifest", {
        "manifest_id": manifest_id,
        "command_id": draft["command_id"],
        "environment_binding_digest": binding.binding_digest,
        "manifest_payload": manifest_payload,
        "cmd_applied_at": cmd_applied_at,
        "manifest_digest": sha256_hex(canonical_encode(
            _tuplify(manifest_payload))),
    })
    audit_id = _uid("caudit")
    audit_payload = {
        "command_id": draft["command_id"],
        "command_kind": kind,
        "effect_object_refs": [list(r[:3]) for r in effect_refs],
        "produced_snapshot_refs": [list(r) for r in produced_refs],
        "in_tx_readback_checklist_digest": checklist_digest,
    }
    store.insert_row("command_audit_ledger", {
        "audit_id": audit_id,
        "command_id": draft["command_id"],
        "environment_binding_digest": binding.binding_digest,
        "audit_kind": "APPLIED_WRITE_SET",
        "audit_payload": audit_payload,
        "audited_at": cmd_applied_at,
        "audit_digest": sha256_hex(canonical_encode(
            _tuplify(audit_payload))),
    })
    key = execution_idempotency_key(
        approval["approval_id"], approval["approved_command_item_id"])
    ledger_fields = {
        "affected_domains": tuple(payload_fields["affected_domains"]),
        "approval_ref": approval["approval_id"],
        "approved_effect_snapshot": approved_snapshot,
        "approved_effect_snapshot_digest": approved_snapshot_digest,
        "carried_companion_domains":
            tuple(row54.carried_companion_domains),
        "cmd_applied_at": cmd_applied_at,
        "command_group_id": None,
        "command_id": draft["command_id"],
        "command_kind": kind,
        "companion_bindings": companion_bindings,
        "conflict_domains": derive_conflict_domains(
            kind, tuple(payload_fields["affected_domains"])),
        "effect_object_refs": effect_refs,
        "environment_binding": binding,
        "establish_key_bindings": tuple(plan.get("bindings") or ()),
        "execution_idempotency_key": key,
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": executor["principal_kind"],
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "expected_effect_keys": tuple(
            key_ for _k, _d, _o, key_ in effect_refs),
        "expected_effect_specs": lock_sig,
        "group_execution_order": 0,
        "ledger_write_domains": tuple(row54.ledger_write_domains),
        "payload_digest": sha256_hex(canonical_encode(
            _tuplify(typed))),
        "payload_ref": f"command_draft:{draft['command_id']}",
        "produced_snapshot_domains":
            tuple(row54.produced_snapshot_domains),
        "target_domain": row54.target_domain,
        "target_identity_key": payload_fields["target_identity_key"],
    }
    store.insert_row("command_ledger", {
        "command_id": draft["command_id"],
        "command_group_id": None,
        "command_kind": kind,
        "target_domain": row54.target_domain,
        "target_identity_key": payload_fields["target_identity_key"],
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": key,
        "command_digest": draft["command_digest"],
        "approval_ref": approval["approval_id"],
        "conflict_domains": list(ledger_fields["conflict_domains"]),
        "payload_digest": ledger_fields["payload_digest"],
        "payload_ref": ledger_fields["payload_ref"],
        "cmd_applied_at": cmd_applied_at,
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": executor["principal_kind"],
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {
            "effect_object_refs": [
                [k_, d_, o_, list(key_)] for k_, d_, o_, key_
                in effect_refs],
            "produced_snapshot_refs": [list(r) for r in produced_refs],
            "companion_bindings": [list(b) for b in companion_bindings],
            "approved_effect_snapshot_digest":
                approved_snapshot_digest,
        },
        "command_ledger_digest": digest_of(
            "CommandLedger", ledger_fields),
    })
    receipt_id = _uid("rcpt")
    receipt_fields = {
        "after_snapshot_refs": tuple(produced_refs),
        "approval_ref": approval["approval_id"],
        "approved_effect_snapshot_digest": approved_snapshot_digest,
        "cmd_applied_at": cmd_applied_at,
        "command_digest": draft["command_digest"],
        "command_group_id": None,
        "command_id": draft["command_id"],
        "environment_binding": binding,
        "establish_key_bindings": tuple(plan.get("bindings") or ()),
        "execution_idempotency_key": key,
        "in_tx_readback_checklist_digest": checklist_digest,
        "publication_set_ref": publication_set_id,
        "receipt_id": receipt_id,
    }
    store.insert_row("applied_command_receipt", {
        "receipt_id": receipt_id,
        "command_id": draft["command_id"],
        "command_group_id": None,
        "approval_ref": approval["approval_id"],
        "command_digest": draft["command_digest"],
        "execution_idempotency_key": key,
        "publication_set_ref": publication_set_id,
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": cmd_applied_at,
        "row_payload": {
            "after_snapshot_refs": [list(r) for r in produced_refs],
            "in_tx_readback_checklist_digest": checklist_digest,
        },
        "receipt_digest": digest_of(
            "AppliedCommandReceipt", receipt_fields),
    })
    result = service._result_event(
        attempt=attempt, result_status="SUCCEEDED",
        termination_kind="NORMAL_COMPLETION", failure_audit_ref=None,
        recorded_by=executor, receipt_ref=receipt_id)
    qv = store.fetch_one(
        "queue_version_registration",
        {"queue_version_id": draft["queue_version_id"]})
    service._queue_event(
        queue_version_id=draft["queue_version_id"],
        theme_id=qv["theme_id"], event_kind="COMMAND_APPLIED",
        actor=executor, linked_record_kind="APPLIED_COMMAND_RECEIPT",
        linked_record_ref=receipt_id)
    return {
        "state": "APPLIED",
        "result": result,
        "receipt_id": receipt_id,
        "publication_set_id": publication_set_id,
        "manifest_id": manifest_id,
        "cmd_applied_at": cmd_applied_at,
        "produced_snapshot_refs": [list(r) for r in produced_refs],
        "ledger_event_refs": list(event_ids),
        "reduction_preview_digest": sha256_hex(canonical_encode(
            tuple(event_ids))),
    }


# ---------------------------------------------------------------------------
# Initialization baselines (SS2.14 / SS6.1) -- isolated construction
# form only.  Formal-environment initialization stays BLOCKED and is
# not reachable from this module.
# ---------------------------------------------------------------------------


def register_initialization_baselines(service, *, actor,
                                      historical_identity_root_sets,
                                      run_scope: str) -> list:
    """Persist the seven formal-domain InitializationBaseline rows
    for one isolated environment.  The identity-domain baseline
    carries historical_identity_root_sets (SS2.14 five-point
    completeness is asserted by the caller-supplied constructed
    sets); role domains share one DERIVED_SHARED_BASELINE rule and
    the PRIOR domain baseline carries no role segments (SS2.14)."""
    store = service._store
    binding = service._binding
    rows = []
    with store.transaction():
        store.acquire_environment_lock(__import__(
            "core.contracts.cmd", fromlist=["environment_lock_key"]
        ).environment_lock_key(binding.binding_digest))
        for domain in SEVEN_FORMAL_DOMAINS:
            version = f"{domain}:v0-baseline"
            if domain == "REGISTRY_LIVE_IDENTITY":
                kind = "CONSTRUCTED_RECORDS"
                payload = {
                    "historical_identity_root_sets":
                        {k: list(v) for k, v in
                         historical_identity_root_sets.items()},
                    "baseline_records": [],
                    "run_scope": run_scope,
                }
            elif domain in ("PRIOR_ROLE_T_MINUS_1",
                            "SAME_DAY_ROLE_AS_OF_T"):
                kind = "DERIVED_SHARED_BASELINE"
                payload = {
                    "role_baseline_id":
                        f"role-baseline:{binding.binding_digest[:16]}",
                    "baseline_records": [],
                    "run_scope": run_scope,
                }
            else:
                kind = "VERIFIED_LEGAL_EMPTY"
                payload = {"baseline_records": [], "run_scope": run_scope}
            baseline_id = _uid("base")
            row = {
                "baseline_id": baseline_id,
                "environment_binding_digest": binding.binding_digest,
                "snapshot_domain": domain,
                "baseline_kind": kind,
                "baseline_payload": payload,
                "snapshot_version": version,
                "created_at": _now(),
                "baseline_digest": sha256_hex(canonical_encode(
                    _tuplify(payload))),
            }
            store.insert_row("initialization_baseline", row)
            version_out, _digest, _env = _produce_snapshot(
                store, binding, domain=domain, records=[],
                trade_date="2026-12-17",
                ledger_as_of=_now(), command_id="initialization",
                production_kind="INITIALIZATION_BASELINE")
            rows.append({**row, "snapshot_version_produced":
                         version_out})
    return rows


# ---------------------------------------------------------------------------
# AC-06 dual-shape post-commit readback (SS7.10).  Runs AFTER the main
# transaction commits, in its own transaction, re-reading the
# persisted sections from the store.
# ---------------------------------------------------------------------------


def produce_readback_records(service, *, outcome) -> list:
    store = service._store
    binding = service._binding
    receipt = store.fetch_one(
        "applied_command_receipt",
        {"receipt_id": outcome["receipt_id"]})
    if receipt is None:
        raise CmdContractError(
            "AC-06 readback: the applied receipt is missing after "
            "commit; readback cannot be produced")
    ledger_row = store.fetch_one(
        "command_ledger", {"command_id": receipt["command_id"]})
    if ledger_row is None:
        raise CmdContractError(
            "AC-06 readback: the command ledger row is missing "
            "after commit")
    produced_refs = [tuple(r) for r in
                     outcome["produced_snapshot_refs"]]
    snapshot_digests, recomputed = {}, {}
    for domain, version in produced_refs:
        stored = store.fetch_one(
            "formal_history_snapshot",
            {"environment_binding_digest": binding.binding_digest,
             "snapshot_domain": domain, "snapshot_version": version})
        if stored is None:
            raise CmdContractError(
                f"AC-06 readback: persisted snapshot {domain} "
                f"{version} missing after commit")
        envelope = stored["snapshot"]
        snapshot_digests[domain] = stored["content_digest"]
        recomputed[domain] = _envelope_digest(
            domain, version, envelope["trade_date"],
            envelope["snapshot_as_of_basis"], envelope["records"],
            envelope["coverage_items"])
    record = build_readback_record(
        command_id=receipt["command_id"],
        command_kind=ledger_row["command_kind"],
        produced_snapshot_domains=tuple(d for d, _v in produced_refs),
        snapshot_digests=snapshot_digests,
        recomputed_digests=recomputed,
        ledger_event_refs=tuple(outcome["ledger_event_refs"]),
        reduction_preview_digest=outcome["reduction_preview_digest"],
        cmd_applied_at=receipt["cmd_applied_at"])
    with store.transaction():
        store.insert_row("post_commit_readback_record", {
            "readback_id": _uid("rbk"),
            "command_id": record["command_id"],
            "environment_binding_digest": binding.binding_digest,
            "readback_kind": record["readback_kind"],
            "snapshot_domain": produced_refs[0][0] if produced_refs
            else None,
            "readback_status": record["readback_status"],
            "verified_ledger_event_refs":
                list(record["verified_ledger_event_refs"]),
            "reduction_preview_digest":
                record["reduction_preview_digest"],
            "cmd_applied_at": record["cmd_applied_at"],
            "readback_payload": {
                "readback_kind": record["readback_kind"],
                "readback_status": record["readback_status"],
                "snapshot_domains": list(record["snapshot_domains"]),
                "mismatched_domains":
                    list(record["mismatched_domains"]),
            },
            "readback_digest": record["readback_digest"],
        })
    return [record]
