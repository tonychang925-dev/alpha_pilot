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

import re
import uuid
from datetime import date, datetime, timedelta, timezone

from core.contracts.cmd import (
    HEADER_CARRYING_OBJECT_KINDS,
    LOCK_DERIVED_FIELD_ALIASES,
    RECORD_HEADER_FIELDS,
    RECORD_HEADER_FIELD_SET,
    RECORD_SOURCE_BY_OBJECT_KIND,
    CmdContractError,
    UnifiedFormalRecordHeader,
    assert_payload_forbids_record_header,
    build_readback_record,
    canonical_encode,
    classify_root_overlap,
    derive_conflict_domains,
    derive_expected_effect_specs,
    derive_section54_row,
    derive_spec_derivation,
    digest_of,
    execution_idempotency_key,
    extract_record_header,
    normalize_effect_specs,
    sha256_hex,
    strip_record_header,
    validate_record_source,
    _payload_mapping,
    _spec_norm,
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


def spec_signature(command_kind: str, typed_payload, *,
                   business_effective_date=None,
                   calendar_prev=None,
                   derivation_context=None) -> tuple:
    """The full SS2.11.1 ExpectedEffectSpec set (slice-2 fix round
    item 3): 8-tuples with expected_key / expected_object_id /
    typed_body / body_digest binding, never the signature-only
    (object_kind, domain, spec_ordinal) triple."""
    return derive_expected_effect_specs(
        command_kind, typed_payload,
        business_effective_date=business_effective_date,
        calendar_prev=calendar_prev,
        derivation_context=derivation_context)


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

def _cycle_ordinal(identity_cycle_id, *, mainline_id=None):
    """The numeric ordinal of an identity cycle id of the form
    ``<mainline_id>:cycle-<n>``, or None when the id carries no
    derivable ordinal.  Used ONLY to order the cycles of one
    mainline when a current baseline body must be selected
    without a Live record; an id without a derivable ordinal
    makes that selection ambiguous and the caller fails closed.
    Fix round 5 residual R1: the ordinal tail must be ASCII
    digits only -- the former ``str.isdigit`` test admitted
    Unicode digits (superscripts, full-width digits) that
    ``int()`` then rejected with a bare ValueError escaping the
    contract-error surface; and when ``mainline_id`` is given
    the cycle id must carry that mainline's own prefix, so a
    foreign mainline's cycle can never order this mainline's
    records."""
    text = str(identity_cycle_id)
    if mainline_id is not None and \
            not text.startswith(f"{mainline_id}:cycle-"):
        return None
    marker = ":cycle-"
    idx = text.rfind(marker)
    if idx < 0:
        return None
    tail = text[idx + len(marker):]
    if not tail or not tail.isascii() or not tail.isdigit():
        return None
    return int(tail)


def _select_current_registry_record(records, *, mainline_id):
    """Deterministic current-body selection over the baseline
    REGISTRY records of ONE mainline (fix round 4 item 1; the
    same rule backs the write-set reduction and the derivation
    context, so both read the same current body): a Live record
    wins outright; with no Live record the NEWEST identity
    cycle wins; ghost records (is_live neither True nor False --
    refused at registration by the round-4 shape checks) never
    seed.  Two Live records, duplicate records of one cycle,
    underivable cycle newness or a newness tie all fail closed:
    the selection must never depend on the baseline list order.
    Round 3's Live-last stable sort still let the last-listed
    non-Live record win among several non-Live cycles, so a
    baseline listing [cycle-2 void_duplicate, cycle-1
    confirmed] reduced to the OLD confirmed body and the void
    identity slipped the UB-06 restart gate."""
    # Fix round 9 (R-B1): the key-field guard of the
    # baseline seeding (_require_baseline_identity_record)
    # lives in the selection itself, so EVERY entrance --
    # the write-set reduction caller below and the
    # derivation context in the ledger service -- reads the
    # same discipline: a record whose mainline_id /
    # identity_cycle_id is missing or mistyped (an
    # unhashable list / dict, or a silent None / int / bool)
    # fails closed with CmdContractError here, never a bare
    # KeyError / TypeError from the grouping reads below and
    # never a silent wrong-type pass.  The round-8 shape
    # guarded only the reduction seeding loop, so the
    # derivation entrance still crashed or mis-read the
    # same input.
    for record in records:
        if not isinstance(record, dict):
            raise CmdContractError(
                "SS2.14:a baseline REGISTRY entry is not a "
                "record; the selection fails closed")
        _require_baseline_identity_record(record, "registry")
    # Fix round 5 residual R1: the selection is fail-closed on
    # ANY record whose is_live is not an exact bool -- the
    # round-4 shape only partitioned True / False and silently
    # ignored a ghost record, so a baseline listing [cycle-2
    # void ghost, cycle-1 confirmed] still selected the OLD
    # confirmed body (the UB-06 resurrection shape).  Duplicate
    # records of one cycle now fail closed across the Live /
    # non-Live partition too: a cycle listed once Live and once
    # exited is two records of one cycle, never a Live win.
    for record in records:
        if type(record.get("is_live")) is not bool:
            raise Slice2Blocked(
                "BASELINE_REGISTRY_GHOST_RECORD",
                f"SS2.14:mainline {mainline_id} carries a "
                "baseline REGISTRY record whose is_live is "
                f"{record.get('is_live')!r}, not a bool; a "
                "ghost record is never silently ignored and "
                "the selection fails closed")
    by_cycle_all = {}
    for record in records:
        by_cycle_all.setdefault(
            record["identity_cycle_id"], []).append(record)
    for cycle_id, group in by_cycle_all.items():
        if len(group) > 1:
            raise Slice2Blocked(
                "BASELINE_CURRENT_BODY_AMBIGUOUS",
                f"SS2.14:mainline {mainline_id} carries "
                f"{len(group)} baseline REGISTRY records for "
                f"cycle {cycle_id}; the current body is "
                "ambiguous and fails closed")
    live = [r for r in records if r.get("is_live") is True]
    if len(live) > 1:
        raise Slice2Blocked(
            "BASELINE_CURRENT_BODY_AMBIGUOUS",
            f"SS2.14:mainline {mainline_id} carries "
            f"{len(live)} Live baseline REGISTRY records; the "
            "current body is ambiguous and fails closed")
    if live:
        return live[0]
    non_live = [r for r in records if r.get("is_live") is False]
    if not non_live:
        return None
    by_cycle = {}
    for record in non_live:
        by_cycle.setdefault(
            record["identity_cycle_id"], []).append(record)
    if len(by_cycle) == 1:
        return non_live[0]
    ordinals = {}
    for cycle_id in by_cycle:
        ordinal = _cycle_ordinal(cycle_id, mainline_id=mainline_id)
        if ordinal is None:
            raise Slice2Blocked(
                "BASELINE_CURRENT_BODY_AMBIGUOUS",
                f"SS2.14:mainline {mainline_id} carries "
                "several non-Live cycles and the newness of "
                f"cycle {cycle_id} is not derivable from its "
                "id; the current body is ambiguous and fails "
                "closed")
        ordinals[cycle_id] = ordinal
    if len(set(ordinals.values())) != len(ordinals):
        raise Slice2Blocked(
            "BASELINE_CURRENT_BODY_AMBIGUOUS",
            f"SS2.14:mainline {mainline_id} carries non-Live "
            "cycles with tied newness; the current body is "
            "ambiguous and fails closed")
    newest = max(by_cycle, key=lambda c: ordinals[c])
    return by_cycle[newest][0]


def _paired_scope_record(registry_body, scope_records, *,
                         mainline_id):
    """The ONE Scope record paired with a selected current
    Registry body by (identity_cycle_id, current_scope_version)
    (fix round 5 residual R2, shared by the write-set reduction
    and the derivation context so both read the same truth).
    A Live current body must pair with EXACTLY one Scope
    record: none at all -- the round-4 gap, where a mainline
    with no Scope records was never checked -- or two or more
    both fail closed.  A non-Live body pairs with none (returns
    None) unless Scope records exist for the mainline, in which
    case exactly one must pair.

    Fix round 10 item 3: the identity-key guard lives in
    the pairing body itself.  The round-9 shape read the
    Scope keys by equality only, so a garbage Scope record
    beside a good one (cycle a list / missing, scope_version
    a list) was silently ignored at the derivation entrance
    while the reduction entrance -- which seeds through
    _require_baseline_identity_record -- refused the same
    input outright: one input, two calibres.  Every Scope
    record is dict-checked here and read through that same
    guard, and the Registry body is dict-checked, so both
    entrances fail closed identically with a plain
    CmdContractError; a well-formed superseded Scope record
    passes the guard untouched and simply does not pair."""
    if not isinstance(registry_body, dict):
        raise CmdContractError(
            "SS2.14:the Registry body to pair a Scope "
            "record with is not a record; the pairing "
            "fails closed")
    for record in scope_records:
        if not isinstance(record, dict):
            raise CmdContractError(
                "SS2.14:a baseline Scope record is not a "
                "record dict; the pairing fails closed")
        _require_baseline_identity_record(record, "scopes")
    paired = [
        r for r in scope_records
        if r.get("identity_cycle_id") ==
        registry_body.get("identity_cycle_id")
        and r.get("scope_version") ==
        registry_body.get("current_scope_version")]
    if registry_body.get("is_live") is True:
        if len(paired) != 1:
            raise Slice2Blocked(
                "BASELINE_SCOPE_UNPAIRED",
                "SS2.14:the selected Live Registry body of "
                f"{mainline_id} must pair with exactly one "
                f"Scope record; {len(paired)} paired -- a Live "
                "identity without its companion Scope record "
                "fails closed, never silently scopeless")
        return paired[0]
    if scope_records and len(paired) != 1:
        raise Slice2Blocked(
            "BASELINE_SCOPE_UNPAIRED",
            "SS2.14:Scope records exist for "
            f"{mainline_id} but {len(paired)} pair with its "
            "current Registry body; the pairing fails closed")
    return paired[0] if paired else None


def _segment_key(body):
    """The SS2.10.1 QualificationKey four-tuple of a pool
    record body, read from the structured qualification_key
    field (fix round 5 item 1.4: every downstream read point
    goes through this one reader, never the former flat
    stock_id / domain_type / domain_id / path_id body fields).

    Fix round 7 group 3: a body without a structured
    qualification_key, a non-dict key, or a key missing one
    of the four fields is a CmdContractError -- the reader
    never lets a bare KeyError / TypeError escape, whatever
    shape a persisted body was tampered into."""
    if not isinstance(body, dict) or \
            not isinstance(body.get("qualification_key"), dict):
        raise CmdContractError(
            "SS2.10.1:pool record body carries no structured "
            "qualification_key record; the key reader fails "
            "closed")
    key = body["qualification_key"]
    fields = []
    for field in ("stock_id", "domain_type", "domain_id",
                  "path_id"):
        if field not in key:
            raise CmdContractError(
                "SS2.10.1:qualification_key carries no "
                f"{field}; the key reader fails closed")
        fields.append(key[field])
    fields = tuple(fields)
    # Fix round 6 item 7 (the review's either/or, resolved to
    # the separator-ban leg): the projection string joins the
    # four fields with "|", which is injective only over
    # separator-free fields -- so a field carrying "|" is
    # refused here, at the one reader every producer /
    # consumer of the key goes through.  The length-prefix
    # alternative would rewrite the persisted projection
    # format and the caller-side subject-string form for no
    # gain in injectivity over the admitted domain.
    if any(not isinstance(f, str) or "|" in f for f in fields):
        raise CmdContractError(
            "SS2.10.1:qualification_key fields must be "
            "strings free of the '|' separator; the "
            "projection key encoding is injective only over "
            "separator-free fields")
    return fields


def _previous_exited_segment(segments, key, exited_ids):
    """The SS2.10.2 previous segment of an admission, under
    the ONE tie rule (fix round 7 group 1) that the
    derivation context and the ADMIT planner both read:
    among the exited segments carrying the admission
    QualificationKey, the previous segment is the one with
    the greatest entry_trade_date; ties are broken by state
    insertion order -- baseline segments seed first, then
    ledger segments in application order -- with the LAST
    inserted winning.  The round-6 shapes disagreed on a
    same-day tie (the derivation kept the first maximum
    under a strictly-greater comparison, the planner took
    the sorted last), so a legal same-day churn admission
    derived one previous segment and planned another and
    finalised EFFECT_BODY_MISMATCH."""
    previous = None
    previous_entry = None
    for segment_id, body in segments.items():
        if segment_id not in exited_ids:
            continue
        if _segment_key(body) != key:
            continue
        entry = body["entry_trade_date"]
        if previous is None or entry >= previous_entry:
            previous = segment_id
            previous_entry = entry
    return previous


def _require_baseline_pool_segment(record):
    """Fix round 7 group 2: the shape a persisted baseline
    ACTIVE_POOL record must carry before ANY entrance (the
    reduction seeding in _reduce, the derivation seeding in
    the ledger service) may read it: a dict whose
    qualification_segment_id and entry_trade_date are
    strings and whose qualification_key passes the one key
    reader.  Anything else is a CmdContractError -- a
    tampered persisted baseline payload fails closed at
    every entrance, never a bare KeyError / TypeError."""
    if not isinstance(record, dict):
        raise CmdContractError(
            "SS2.14:a baseline ACTIVE_POOL record is not a "
            "record dict; the entrance fails closed")
    if type(record.get("qualification_segment_id")) is not str or \
            type(record.get("entry_trade_date")) is not str:
        raise CmdContractError(
            "SS2.14:a baseline ACTIVE_POOL record carries a "
            "missing or mistyped qualification_segment_id / "
            "entry_trade_date; the entrance fails closed")
    _segment_key(record)


def _segment_key_string(body):
    # Fix round 6 item 7: "|".join over the separator-free
    # field domain _segment_key admits is injective; the
    # round-5 shape admitted "|" inside fields, so two
    # distinct keys could fold onto one projection string
    # and only the DB unique index caught the collision
    # downstream.  _segment_key now refuses such fields.
    return "|".join(_segment_key(body))


def _record_set(value, what):
    """Fix round 8 group 1: the ONE record-set reader every
    persisted-payload entrance shares (the baseline seeding
    and the event loop in _reduce, the derivation context in
    the ledger service, the historical-entries and coverage
    readers below).  A record set is either a dict or a list
    of [key, value] pairs; the pairs form is normalised to the
    same dict at EVERY entrance.  Anything else -- a bare
    scalar, a pair that is not a two-element list / tuple, a
    two-character string masquerading as a pair, a non-string
    key -- is a CmdContractError, never a bare AttributeError /
    TypeError / ValueError and never a silent mis-read.  The
    round-7 shapes each normalised inline: the derivation
    accepted list pairs the reduction crashed on, a string
    element of a list payload was silently unpacked into a
    one-letter key, and a non-iterable baseline_records member
    escaped both entrances as a bare TypeError.
    Fix round 9 (A8-1): a duplicate key in the pairs form
    fails closed too -- the round-8 shape silently let a
    later pair overwrite an earlier one (a good
    baseline_records pair wiped by a trailing empty pair),
    where _payload_mapping refuses duplicates outright."""
    if isinstance(value, dict):
        return value
    if isinstance(value, (list, tuple)):
        out = {}
        for pair in value:
            if not isinstance(pair, (list, tuple)) or \
                    len(pair) != 2 or \
                    not isinstance(pair[0], str):
                raise CmdContractError(
                    f"SS2.14:{what} is not a record set; the "
                    "entrance fails closed")
            if pair[0] in out:
                raise CmdContractError(
                    f"SS2.14:{what} carries the key "
                    f"{pair[0]!r} twice; the entrance fails "
                    "closed")
            out[pair[0]] = pair[1]
        return out
    raise CmdContractError(
        f"SS2.14:{what} is not a record set; the entrance "
        "fails closed")


def _baseline_records(payload, what):
    """Fix round 8 group 1: the baseline_records member of a
    baseline payload, read through the same discipline at both
    entrances: absent means empty; anything that is not a
    list of record dicts is a CmdContractError."""
    records = payload.get("baseline_records")
    if records is None:
        return []
    if not isinstance(records, (list, tuple)):
        raise CmdContractError(
            f"SS2.14:{what} baseline_records is not a record "
            "list; the entrance fails closed")
    out = []
    for record in records:
        if not isinstance(record, dict):
            raise CmdContractError(
                f"SS2.14:{what} baseline_records carries a "
                "non-record entry; the entrance fails closed")
        out.append(record)
    return out


def _require_reduce_key_str(body, field, kind):
    """Fix round 8 group 2: the type guard the reduction
    applies to every id a ledger body is filed under -- the
    same discipline the derivation context applies at its
    event entrance (fix round 7 group 3).  A missing or
    mistyped (e.g. unhashable) id is a CmdContractError,
    never a bare KeyError / TypeError from the filing read."""
    if type(body.get(field)) is not str:
        raise CmdContractError(
            f"SS2.14:ledger {kind} body carries a missing or "
            f"mistyped {field}; the reduction fails closed")


def _require_baseline_identity_record(record, bucket):
    """Fix round 8 group 2 (same-class, baseline leg): a
    baseline Registry / Scope record the reduction seeds by
    its key fields carries those fields as strings -- the
    pairing and grouping reads in _reduce index them
    directly, so a missing or mistyped field fails closed
    here, never a bare KeyError downstream."""
    if type(record.get("mainline_id")) is not str or \
            type(record.get("identity_cycle_id")) is not str or \
            (bucket == "scopes" and
             type(record.get("scope_version")) is not str):
        raise CmdContractError(
            "SS2.14:a baseline identity / scope record "
            "carries a missing or mistyped key field; the "
            "reduction fails closed")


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
        # Round-13 residual R4: every RegistryRecord body ever
        # reduced (baseline records first, then ledger events) --
        # the SS2.2.4 FADE universe and the T-1 companion are
        # computed over ALL identity cycles, not only the selected
        # current body per mainline.
        # Record-header hard gate: the retired ledger-row proxy
        # maps (record_applied / change_applied_at) are replaced
        # by the real 14-field UnifiedFormalRecordHeader carried
        # directly on every baseline and command record.
        "registry_versions": [],
    }
    # SS2.14: the reduction source is BaselineSource(d) + the domain
    # event ledger.  Baseline records seed the state first (identity,
    # scope and pool domains), ledger events then apply on top.
    registry_baseline_records = []
    scope_baseline_records = []
    for domain, bucket in (("REGISTRY_LIVE_IDENTITY", "registry"),
                           ("LIVE_SCOPE", "scopes"),
                           ("ACTIVE_POOL_T_MINUS_1", "pool_segments")):
        baseline_row = _baseline_payload(store, binding_digest, domain)
        if baseline_row is None:
            continue
        # Fix round 8 group 1: the payload and its records are
        # read through the shared record-set reader, exactly
        # as at the derivation entrance -- the round-7 shape
        # read .get on the raw payload here, so a non-record
        # payload escaped as a bare AttributeError and the
        # legitimate list-pairs form the derivation accepts
        # crashed this entrance.
        _payload = _record_set(
            baseline_row["baseline_payload"],
            "an initialization baseline payload")
        for record in _baseline_records(
                _payload, "an initialization baseline payload"):
            # Fix round 8 group 2 (same-class, baseline leg):
            # the identity / scope records this seeding files
            # and pairs by key fields carry those fields as
            # strings, or the entrance fails closed.
            if bucket in ("registry", "scopes"):
                _require_baseline_identity_record(record, bucket)
            if bucket == "registry":
                registry_baseline_records.append(record)
                state["registry_versions"].append(record)
            elif bucket == "scopes":
                # SS2.14 (fix round 2 group 3): a baseline Scope
                # record seeds the reduction ONLY when it pairs
                # with a baseline Registry record by (mainline_id,
                # identity_cycle_id, current_scope_version); an
                # unpaired scope record must never silently
                # override a Live identity's Root set.
                paired = any(
                    r["mainline_id"] == record["mainline_id"] and
                    r["identity_cycle_id"] ==
                    record["identity_cycle_id"] and
                    r.get("current_scope_version") ==
                    record["scope_version"]
                    for r in registry_baseline_records)
                if not paired:
                    raise Slice2Blocked(
                        "BASELINE_SCOPE_UNPAIRED",
                        "SS2.14:baseline LIVE_SCOPE record "
                        f"{record.get('mainline_id')} / "
                        f"{record.get('scope_version')} pairs with "
                        "no baseline REGISTRY record; the reduction "
                        "fails closed")
                scope_baseline_records.append(record)
            else:
                # Fix round 7 group 2 (all entrances): the
                # baseline pool segment entrance carries the
                # same guard as the derivation entrance -- a
                # malformed persisted record fails closed with
                # CmdContractError, never a bare KeyError /
                # TypeError from the seeding read.
                _require_baseline_pool_segment(record)
                state["pool_segments"][
                    record["qualification_segment_id"]] = record
    # SS2.14 BaselineSource(d) for the role / fade / annotation
    # domains (Codex round-2 R2-02; round-13 fix batch 7): the
    # loop above seeded only Registry / Scope / Pool, so a
    # baseline active leader was invisible to planning and to
    # the sections (a duplicate APPOINT stayed reachable and a
    # VERIFIED_ABSENT claim could be fabricated), and baseline
    # fades / annotations could not exist at all.  The SAME_DAY
    # baseline is the ONE role baseline: its tenures seed the
    # current tenures AND the version history with provenance
    # (valid_from / valid_to / revocation fields) intact, and
    # PRIOR_ROLE_T_MINUS_1 -- whose baseline_records are ()
    # by registrar rule -- reads this same seed through the
    # shared role_baseline_id, never a copy.  Baseline fade /
    # exit / annotation bodies seed the same buckets the
    # ledger events fill below, so a pre-existing formal fade
    # BLOCKS a duplicate CONFIRM_FADE and can serve as the
    # CONFIRMED_FORMAL_FADE basis of a later EXIT_LIVE, and a
    # baseline annotation BLOCKS a duplicate ANNOTATE.
    # Baseline records carry no record_applied stamp -- they
    # were never applied by a command (the UB-13 origin rule).
    for _seed_domain in ("SAME_DAY_ROLE_AS_OF_T",
                         "FORMAL_FADE_CMD", "FORMAL_ANNOTATION"):
        _seed_row = _baseline_payload(
            store, binding_digest, _seed_domain)
        if _seed_row is None:
            continue
        _seed_payload = _record_set(
            _seed_row["baseline_payload"],
            "an initialization baseline payload")
        for _seed_record in _baseline_records(
                _seed_payload,
                "an initialization baseline payload"):
            _seed_kind = _seed_record.get("record_kind")
            # Round-13 fix batch 8 (7886681103 item 1): a
            # persisted baseline record that matches NONE of
            # its domain's seed shapes is malformed persisted
            # state -- the batch-7 conditions SKIPPED it
            # silently, so a tampered or corrupt baseline
            # quietly changed the reduction.  Every non-match
            # now fails the reduction closed, exactly as the
            # Registry / Scope / Pool seed entrances do.
            if _seed_domain == "SAME_DAY_ROLE_AS_OF_T":
                if _seed_kind != "ROLE_TENURE" or \
                        type(_seed_record.get(
                            "role_record_id")) is not str:
                    raise CmdContractError(
                        "SS2.14:a SAME_DAY baseline record "
                        f"carries record_kind {_seed_kind!r} "
                        "or a missing / mistyped "
                        "role_record_id; the reduction fails "
                        "closed")
                state["tenures"][
                    _seed_record["role_record_id"]] = _seed_record
                state["tenure_versions"].append(_seed_record)
            elif _seed_domain == "FORMAL_FADE_CMD":
                if _seed_kind not in (
                        "FADE_CONFIRMATION_EVENT",
                        "LIVE_EXIT_EVENT") or \
                        type(_seed_record.get(
                            "mainline_id")) is not str or \
                        type(_seed_record.get(
                            "identity_cycle_id")) is not str:
                    raise CmdContractError(
                        "SS2.14:a FORMAL_FADE_CMD baseline "
                        f"record carries record_kind "
                        f"{_seed_kind!r} or a missing / "
                        "mistyped identity key; the reduction "
                        "fails closed")
                _seed_key = (_seed_record["mainline_id"],
                             _seed_record["identity_cycle_id"])
                if _seed_kind == "FADE_CONFIRMATION_EVENT":
                    state["fades"][_seed_key] = _seed_record
                else:
                    state["exits"][_seed_key] = _seed_record
            elif _seed_domain == "FORMAL_ANNOTATION":
                if _seed_kind != "MAINLINE_ANNOTATION" or \
                        type(_seed_record.get(
                            "mainline_id")) is not str or \
                        type(_seed_record.get(
                            "identity_cycle_id")) is not str:
                    raise CmdContractError(
                        "SS2.14:a FORMAL_ANNOTATION baseline "
                        f"record carries record_kind "
                        f"{_seed_kind!r} or a missing / "
                        "mistyped identity key; the reduction "
                        "fails closed")
                state["annotations"][
                    (_seed_record["mainline_id"],
                     _seed_record["identity_cycle_id"])] = \
                    _seed_record
    # Fix round 4 item 1: the current Registry body of each
    # mainline is selected by the deterministic rule in
    # _select_current_registry_record (Live wins, else newest
    # cycle, ambiguity fails closed) -- never by the
    # caller-controlled baseline list order.  The Scope seed of
    # a mainline is the Scope record paired with the SELECTED
    # Registry body; Scope records paired only with a superseded
    # cycle must never seed as the current Scope.
    _registry_by_mainline = {}
    for record in registry_baseline_records:
        _registry_by_mainline.setdefault(
            record["mainline_id"], []).append(record)
    _selected_registry = {}
    for mainline_id, records in _registry_by_mainline.items():
        selected = _select_current_registry_record(
            records, mainline_id=mainline_id)
        if selected is not None:
            _selected_registry[mainline_id] = selected
            state["registry"][mainline_id] = selected
            if selected.get("is_live") is True:
                # Fix round 5 residual R2: a selected Live body
                # with NO baseline Scope records at all must
                # fail closed here -- the round-4 loop below
                # only iterates mainlines that HAVE Scope
                # records, so a scopeless Live identity slipped
                # through unchecked.
                _paired_scope_record(
                    selected,
                    [r for r in scope_baseline_records
                     if r["mainline_id"] == mainline_id],
                    mainline_id=mainline_id)
    _scope_by_mainline = {}
    for record in scope_baseline_records:
        _scope_by_mainline.setdefault(
            record["mainline_id"], []).append(record)
    for mainline_id, records in _scope_by_mainline.items():
        selected = _selected_registry.get(mainline_id)
        paired = [] if selected is None else [
            r for r in records
            if r["identity_cycle_id"] ==
            selected["identity_cycle_id"]
            and r["scope_version"] ==
            selected.get("current_scope_version")]
        if len(paired) != 1:
            raise Slice2Blocked(
                "BASELINE_SCOPE_UNPAIRED",
                "SS2.14:baseline LIVE_SCOPE records for "
                f"{mainline_id} must pair exactly one-to-one "
                "with the mainline's CURRENT Registry body; a "
                "superseded cycle's Scope record must never "
                "seed as the current Scope and the reduction "
                "fails closed")
        state["scopes"][mainline_id] = paired[0]
    for row in rows:
        # Fix round 8 group 1: the event body is read through
        # the shared record-set reader, exactly as at the
        # derivation entrance -- a malformed list element or
        # a non-record body fails closed with CmdContractError,
        # never a bare TypeError / ValueError / AttributeError
        # and never a silent mis-read.
        body = _record_set(
            row["event_body"],
            f"ledger event {row['domain_event_id']} event body")
        state["event_ids"].append(row["domain_event_id"])
        kind = body.get("record_kind")
        # Fix round 5 item 1 (record_kind ruling): the in-body
        # record_kind must equal the ledger row's event_kind; a
        # body claiming a kind its row does not carry is refused
        # at reduction time, never silently re-interpreted.
        if kind != row["event_kind"]:
            raise Slice2Blocked(
                "EVENT_KIND_BODY_MISMATCH",
                f"SS2.14:ledger event {row['domain_event_id']} "
                f"carries event_kind {row['event_kind']!r} but "
                f"its body record_kind is {kind!r}; the "
                "reduction fails closed")
        # Fix round 8 group 2: the ledger seeding carries the
        # same type guards the derivation context applies at
        # its event entrance (fix round 7 group 3) -- the id a
        # body is filed under must be a string, and a pool
        # body must carry a string entry date and a readable
        # qualification_key AT INGESTION.  The round-7
        # reduction filed bodies unchecked, so a missing /
        # unhashable id escaped as a bare KeyError / TypeError
        # and a pool segment without an entry date only died
        # later, inside _previous_exited_segment, as a bare
        # KeyError.
        if kind in ("REGISTRY_RECORD", "SCOPE_RECORD"):
            _require_reduce_key_str(body, "mainline_id", kind)
        elif kind in ("FADE_CONFIRMATION_EVENT",
                      "LIVE_EXIT_EVENT", "MAINLINE_ANNOTATION"):
            _require_reduce_key_str(body, "mainline_id", kind)
            _require_reduce_key_str(
                body, "identity_cycle_id", kind)
        elif kind == "ROLE_TENURE":
            _require_reduce_key_str(body, "role_record_id", kind)
        elif kind == "POOL_QUALIFICATION_RECORD":
            _require_reduce_key_str(
                body, "qualification_segment_id", kind)
            _require_reduce_key_str(body, "entry_trade_date", kind)
            _segment_key(body)
        elif kind == "POOL_EXIT_EVENT":
            _require_reduce_key_str(
                body, "qualification_segment_id", kind)
        if kind == "REGISTRY_RECORD":
            state["registry"][body["mainline_id"]] = body
            state["registry_versions"].append(body)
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
        elif kind == "INTERMEDIATE_STATE_REGISTRATION":
            # Companion registration events (SS2.13
            # intermediate states): the fade / exit planners
            # persist them on the fade domain's ledger and
            # the envelopes consume them through their
            # intermediate refs; they are filed into no
            # reduction bucket BY DESIGN.
            pass
        else:
            # Round-13 fix batch 8 (7886681103 item 1,
            # same-class): a persisted ledger event whose
            # record_kind belongs to no filing bucket and is
            # not the one companion kind was silently dropped
            # from the reduction; it now fails the reduction
            # closed.
            raise CmdContractError(
                "SS2.14:ledger event "
                f"{row['domain_event_id']} carries "
                f"record_kind {kind!r}, which belongs to no "
                "reduction bucket; the reduction fails "
                "closed")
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
        if mainline_id is not None and \
                body["qualification_key"]["domain_id"] != mainline_id:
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


def _root_id_tuple(value, what):
    """Fix round 9 (A8-1): a historical Root id set is a list
    / tuple of id strings.  A bare scalar is not iterable, a
    string would silently unpack into one-letter roots and a
    non-string element is not a Root id -- all fail closed
    with CmdContractError, never a bare TypeError / ValueError
    and never a silent character split.  Fix round 10 item 2:
    an EMPTY set fails closed too, in both entry forms --
    an empty historical entry normalised to () and was
    classified NEW, silently flipping the UB-18
    UNKNOWN_BLOCKED of a missing historical source into a
    creatable identity (a silent erasure)."""
    if not isinstance(value, (list, tuple)) or \
            not value or \
            any(type(root) is not str for root in value):
        raise CmdContractError(
            f"SS2.14:{what} is not a non-empty Root id "
            "list; the entrance fails closed")
    return tuple(value)


def _historical_entries(baseline_row):
    """historical_identity_root_sets as a list of entry dicts
    (SS2.14 HistoricalIdentityRootSetEntry six-field form), or None
    when the identity baseline is missing / UNKNOWN_INITIAL -- the
    SS10.4 baseline-missing gate.  The legacy {mainline_id: roots}
    mapping shape is normalised with cycle/status/source None.
    Fix round 9 (A8-1): the inner members carry the same
    guard discipline as every other entrance -- a scalar or
    string sets member, a non-record entry, an entry missing
    the fields the readers index (mainline_id,
    identity_cycle_id, canonical_member_root_ids) and a Root
    set that is not a list of id strings all fail closed with
    CmdContractError, never a bare TypeError / ValueError /
    KeyError and never a silent character split of a string
    Root set."""
    if baseline_row is None:
        return None
    payload = _record_set(
        baseline_row["baseline_payload"],
        "an initialization baseline payload")
    if payload.get("baseline_kind") == "UNKNOWN_INITIAL":
        return None
    sets = payload.get("historical_identity_root_sets")
    if sets is None:
        return None
    if isinstance(sets, dict):
        for mainline_id in sets:
            if type(mainline_id) is not str:
                raise CmdContractError(
                    "SS2.14:a historical Root set carries a "
                    "non-string mainline id; the entrance "
                    "fails closed")
        return [{
            "mainline_id": mainline_id,
            "identity_cycle_id": None,
            "identity_status": None,
            "canonical_member_root_ids": _root_id_tuple(
                roots, "a historical Root set"),
            "source_ref": None,
            "source_digest": None,
        } for mainline_id, roots in sorted(sets.items())]
    if not isinstance(sets, (list, tuple)):
        raise CmdContractError(
            "SS2.14:historical_identity_root_sets is "
            "neither a mapping nor an entry list; the "
            "entrance fails closed")
    out = []
    for entry in sets:
        if not isinstance(entry, dict):
            raise CmdContractError(
                "SS2.14:a historical Root set entry is not "
                "a record; the entrance fails closed")
        entry = dict(entry)
        # Fix round 10 item 1: the list-form cycle is a
        # TYPE check, not a presence check -- a None / int /
        # bool / list / dict cycle passed silently on the
        # round-9 shape and could never equal a confirmed
        # record's cycle, so a void entry's divergence /
        # void check against that record was skipped whole
        # at the RESTART divergence guard downstream.
        if type(entry.get("mainline_id")) is not str or \
                type(entry.get("identity_cycle_id")) is not str or \
                "canonical_member_root_ids" not in entry:
            raise CmdContractError(
                "SS2.14:a historical Root set entry carries "
                "a missing or mistyped key field; the "
                "entrance fails closed")
        entry["canonical_member_root_ids"] = _root_id_tuple(
            entry["canonical_member_root_ids"],
            "a historical Root set entry")
        out.append(entry)
    return out


def _historical_root_sets(baseline_row):
    """historical_identity_root_sets as {mainline_id: (roots, ...)}
    (first entry per mainline; kept for the restart target lookup)."""
    entries = _historical_entries(baseline_row)
    if entries is None:
        return None
    out = {}
    for entry in entries:
        out.setdefault(
            entry["mainline_id"], entry["canonical_member_root_ids"])
    return out


def _approved_pending_root_sets(store, binding_digest, *,
                                exclude_command_id=None,
                                exclude_group_id=None):
    """Root sets of ESTABLISH/RESTART commands that are
    OWNER_APPROVED but not yet APPLIED / WITHDRAWN / BLOCKED
    (SS10.4 symmetric guard leg), excluding the command itself and
    its own command-group members."""
    applied_ids = {
        r["command_id"] for r in store.fetch_rows(
            "command_ledger",
            {"environment_binding_digest": binding_digest})}
    # SS10.4 / C5.5 (fix round 2 group 1): a command whose attempt
    # already finalised BLOCKED released its Root placeholder --
    # BLOCKED commands never enter command_ledger, so without this
    # leg their Root sets would pin every later overlapping command
    # at HELD_UB17 forever.  The BLOCKED attempt-result event is
    # the release evidence; FAILED (technical) attempts do NOT
    # release (the design names BLOCKED only).
    attempt_command = {
        r["attempt_id"]: r["command_id"] for r in store.fetch_rows(
            "command_attempt",
            {"environment_binding_digest": binding_digest})}
    blocked_ids = {
        attempt_command[r["attempt_id"]]
        for r in store.fetch_rows(
            "command_attempt_result_event",
            {"result_status": "BLOCKED"})
        if r["attempt_id"] in attempt_command}
    out = []
    for draft in store.fetch_rows(
            "command_draft",
            {"environment_binding_digest": binding_digest}):
        if draft["command_kind"] not in (
                "ESTABLISH_MAINLINE", "RESTART_MAINLINE"):
            continue
        if draft["command_id"] == exclude_command_id:
            continue
        if exclude_group_id is not None and \
                draft["command_group_id"] == exclude_group_id:
            continue
        if draft["command_id"] in applied_ids:
            continue
        if draft["command_id"] in blocked_ids:
            continue
        approval = store.fetch_one(
            "owner_approval_record",
            {"environment_binding_digest": binding_digest,
             "command_id": draft["command_id"]})
        if approval is None or \
                approval["approval_decision"] != "APPROVED":
            continue
        withdrawn = store.fetch_rows(
            "owner_decision_event",
            {"approval_ref": approval["approval_id"],
             "decision_kind": "WITHDRAW_BEFORE_EXECUTION"})
        if withdrawn:
            continue
        payload = draft["payload"] or {}
        typed = _payload_mapping(payload.get("typed_payload") or ())
        # Fix round 11: a DECLARED Root set is validated by
        # the one Root-set reader even when it is empty -- the
        # old truthiness chain silently SKIPPED an empty list
        # (and fell through to restart_root_ids), so an
        # approved draft whose persisted roots were tampered
        # to [] dropped out of the pending leg entirely and
        # the grid classified NEW over the UB-17 block.  Only
        # a draft declaring NO Root field at all stays out of
        # the pending leg.
        roots = typed.get("root_identity_refs")
        if roots is None:
            roots = typed.get("restart_root_ids")
        if roots is not None:
            out.append(_root_id_tuple(
                roots, "an approved pending Root set"))
    return out


def evaluate_root_grid(store, binding_digest, *, root_refs,
                       exclude_command_id=None, exclude_group_id=None,
                       exclude_mainline_id=None) -> dict:
    """SS10.4 full Root grid verdict for one candidate Root set,
    shared by the approval entry (SS10.4 C5.5, environment-lock
    serialised) and the in-lock execution planners (slice-2 fix
    round item 1).  Legs: ledger-reduced Live Scope Root sets
    (baseline identities included via the SS2.14 reduction seed),
    historical non-Live sets (baseline entries + ledger-exited
    cycles), and approved-but-unexecuted ESTABLISH/RESTART Root
    sets with self / same-group exclusion."""
    baseline_row = _baseline_payload(
        store, binding_digest, "REGISTRY_LIVE_IDENTITY")
    entries = _historical_entries(baseline_row)
    if entries is None:
        return {"status": "UNKNOWN_BLOCKED",
                "diagnostic":
                    "UB-18:BASELINE_HISTORICAL_ROOT_SET_MISSING",
                "queue_root_refs": tuple(sorted(root_refs)),
                "baseline_root_refs": None,
                "overlap_root_refs": ()}
    state = _reduce(store, binding_digest)
    live_sets = []
    for mainline_id, registry in state["registry"].items():
        if registry.get("is_live") is not True:
            continue
        scope = state["scopes"].get(mainline_id)
        if scope is None:
            return {"status": "UNKNOWN_BLOCKED",
                    "diagnostic":
                        "UB-17:LIVE_SCOPE_MISSING_FOR_LIVE_IDENTITY",
                    "queue_root_refs": tuple(sorted(root_refs)),
                    "baseline_root_refs": None,
                    "overlap_root_refs": ()}
        # Fix round 11: the persisted Scope body reaches
        # this leg unvalidated (the LIVE_SCOPE seeding checks
        # identity keys only), so the member Root set goes
        # through the one Root-set reader -- a bare tuple()
        # normalised [] to () and unpacked a string into
        # one-letter roots, both classified NEW over the
        # UB-17 block.
        live_sets.append(_root_id_tuple(
            scope.get("member_root_ids"),
            "a Live Scope member_root_ids"))
    historical_sets = [
        tuple(e["canonical_member_root_ids"]) for e in entries
        if e["mainline_id"] != exclude_mainline_id]
    for mainline_id, registry in state["registry"].items():
        if registry.get("is_live") is True:
            continue
        if mainline_id == exclude_mainline_id:
            continue
        scope = state["scopes"].get(mainline_id)
        if scope is not None:
            # Fix round 11: same reader, same reason as the
            # Live leg above -- an exited identity's persisted
            # Scope member_root_ids is validated here, never
            # bare-tuple() normalised/unpacked into a NEW
            # classification over the UB-18 block.
            historical_sets.append(_root_id_tuple(
                scope.get("member_root_ids"),
                "a historical Scope member_root_ids"))
    pending_sets = _approved_pending_root_sets(
        store, binding_digest, exclude_command_id=exclude_command_id,
        exclude_group_id=exclude_group_id)
    return classify_root_overlap(
        queue_root_refs=tuple(root_refs), live_root_sets=live_sets,
        historical_sets=historical_sets,
        approved_pending_sets=pending_sets)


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


def _aware_moment(value, name):
    """Parse an ISO-8601 datetime (or pass through a datetime)
    and require it to be timezone-aware (SS2.6.1 source field
    guards); anything else is a malformed payload field.  Fix
    round 6 item 6: aware means tzinfo present AND utcoffset()
    not None -- a tzinfo whose utcoffset() returns None was
    formerly accepted as aware (on the baseline side too, see
    _baseline_moment) and mixing it with a truly aware moment
    raised a bare TypeError at the comparison."""
    moment = value
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(
                value.replace("Z", "+00:00"))
        except ValueError:
            moment = None
    if not isinstance(moment, datetime) or moment.tzinfo is None \
            or moment.utcoffset() is None:
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED",
            f"SS2.6.1:typed_payload.{name} must be an aware "
            "ISO-8601 datetime")
    return moment


def _verify_scope_source_asset(port, *, source_fields, roots,
                               stocks):
    """SS2.6.2 command-period Scope source-asset verification
    (Codex round-2 R2-04; round-13 fix batch 7).  The Scope
    draft is built by CMD_DRAFT_BUILDER from a FIXED input
    asset; the execution subject only verifies, never produces
    (SS2.6.2).  The asset is read in-lock through the dedicated
    fixed-asset port by (ref, fixed version): it must exist,
    its recomputed content digest must equal the draft's
    source_digest, its member Root / stock sets must equal the
    draft's member sets exactly, and its mapping ref and
    as-of / cutoff pair must equal the draft's.  An absent
    port, a missing or unreadable asset, or any mismatch
    BLOCKS the whole command -- asset not supplied or not
    verifiable means ESTABLISH / RESTART never proceed
    (SS2.6.2 final rule)."""
    if port is None:
        raise Slice2Blocked(
            "SCOPE_SOURCE_ASSET_UNVERIFIABLE",
            "SS2.6.2:no fixed-asset port is bound; the Scope "
            "source asset cannot be verified and the command "
            "fails closed")
    try:
        asset = port(source_fields["source_asset_ref"],
                     source_fields["source_version_ref"])
    except Slice2Blocked:
        raise
    except Exception as exc:
        # Round-13 fix batch 8 (7886681103 item 2): a port
        # that raises must not leak a bare exception through
        # the planner; the asset is unreadable and the
        # command BLOCKS with the UNREADABLE code family.
        raise Slice2Blocked(
            "SCOPE_SOURCE_ASSET_UNREADABLE",
            "SS2.6.2:the fixed-asset port raised "
            f"{type(exc).__name__} reading the Scope source "
            "asset; the command fails closed") from exc
    if asset is None:
        raise Slice2Blocked(
            "SCOPE_SOURCE_ASSET_MISSING",
            "SS2.6.2:the fixed Scope source asset "
            f"{source_fields['source_asset_ref']!r}@"
            f"{source_fields['source_version_ref']!r} was "
            "never stored; the command fails closed")
    if not isinstance(asset, dict) or \
            asset.get("asset_ref") != \
            source_fields["source_asset_ref"] or \
            asset.get("version_ref") != \
            source_fields["source_version_ref"]:
        raise Slice2Blocked(
            "SCOPE_SOURCE_ASSET_UNREADABLE",
            "SS2.6.2:the resolved Scope source asset content "
            "does not carry its own (asset_ref, version_ref) "
            "identity; the command fails closed")
    try:
        _recomputed_digest = scope_asset_content_digest(asset)
    except Exception as exc:
        # Round-13 fix batch 8 (7886550728 item 3 +
        # 7886681103 item 2): malformed member fields and any
        # other unreadable asset content surface as the
        # UNREADABLE code family, never a bare TypeError.
        raise Slice2Blocked(
            "SCOPE_SOURCE_ASSET_UNREADABLE",
            "SS2.6.2:the Scope source asset content is "
            f"unreadable ({type(exc).__name__}: {exc}); the "
            "command fails closed") from exc
    if _recomputed_digest != source_fields["source_digest"]:
        raise Slice2Blocked(
            "SCOPE_SOURCE_ASSET_DIGEST_MISMATCH",
            "SS2.6.2:the recomputed Scope source asset digest "
            "diverges from the draft source_digest; the asset "
            "and the draft are not the same fixed content")
    if set(asset.get("member_root_ids") or ()) != set(roots) or \
            set(asset.get("member_stock_ids") or ()) != \
            set(stocks):
        raise Slice2Blocked(
            "SCOPE_SOURCE_ASSET_MEMBER_SET_MISMATCH",
            "SS2.6.2:the Scope source asset member Root / "
            "stock sets differ from the draft member sets; "
            "the draft is not built from this fixed asset")
    if asset.get("root_member_mapping_ref") != \
            source_fields["root_member_mapping_ref"]:
        raise Slice2Blocked(
            "SCOPE_SOURCE_ASSET_MAPPING_MISMATCH",
            "SS2.6.2:the Scope source asset "
            "root_member_mapping_ref differs from the draft's")
    if asset.get("source_as_of") != \
            source_fields["source_as_of"] or \
            asset.get("source_cutoff_at") != \
            source_fields["source_cutoff_at"]:
        raise Slice2Blocked(
            "SCOPE_SOURCE_ASSET_ASOF_MISMATCH",
            "SS2.6.2:the Scope source asset as-of / cutoff "
            "pair differs from the draft's fixed input window")


def _verify_fade_candidate_asset(ctx, *, candidate_asset_ref,
                                 candidate_version_ref,
                                 candidate_digest, mainline_id,
                                 live_snapshot_version,
                                 scope_version):
    """SS2.7.1 command-period M09 candidate verification
    (Codex round-2 R2-04; round-13 fix batch 7).  The candidate
    is read in-lock through the fixed-asset port by (ref, fixed
    version): the version token "latest" is forbidden outright
    (SS2.7.1 / SS2.2.1); the asset must exist and be readable;
    its entry_kind must be E3_FADE_R1 (an R2-period result may
    never serve as the confirmation proposal); the six
    handover guards of SS2.7.1 hold item by item (asset type /
    entry kind, direct_candidate_eligible exactly True,
    required_next_step exactly HANDOVER_R1_CANDIDATE_TO_AP_R11B,
    formal_fade_confirmed and live_exit_applied exactly False,
    and the asset's mainline / live snapshot version / scope
    version exactly equal to the target mainline and the
    parent section versions); and the recomputed content
    digest must equal the proposal's candidate_digest, binding
    the immutable proposal to this fixed asset content.  Any
    failure BLOCKS the whole command."""
    if _is_implicit_ref(candidate_version_ref):
        raise Slice2Blocked(
            "CANDIDATE_VERSION_NOT_FIXED",
            "SS2.7.1:candidate_version_ref must be a fixed "
            "version; the implicit token 'latest' (and its "
            "siblings) are forbidden (SS2.2.1)")
    port = ctx.get("fixed_asset_port")
    if port is None:
        raise Slice2Blocked(
            "FADE_CANDIDATE_ASSET_UNVERIFIABLE",
            "SS2.7.1:no fixed-asset port is bound; the M09 "
            "candidate cannot be verified and the command "
            "fails closed")
    try:
        asset = port(candidate_asset_ref, candidate_version_ref)
    except Slice2Blocked:
        raise
    except Exception as exc:
        # Round-13 fix batch 8 (7886681103 item 2): port
        # exceptions convert to the UNREADABLE code family;
        # no bare exception crosses the planner.
        raise Slice2Blocked(
            "FADE_CANDIDATE_ASSET_UNREADABLE",
            "SS2.7.1:the fixed-asset port raised "
            f"{type(exc).__name__} reading the M09 "
            "candidate; the command fails closed") from exc
    if asset is None:
        raise Slice2Blocked(
            "FADE_CANDIDATE_ASSET_MISSING",
            "SS2.7.1:the fixed M09 candidate asset "
            f"{candidate_asset_ref!r}@"
            f"{candidate_version_ref!r} was never stored; "
            "the command fails closed")
    if not isinstance(asset, dict) or \
            asset.get("asset_ref") != candidate_asset_ref or \
            asset.get("version_ref") != candidate_version_ref:
        raise Slice2Blocked(
            "FADE_CANDIDATE_ASSET_UNREADABLE",
            "SS2.7.1:the resolved candidate content does not "
            "carry its own (asset_ref, version_ref) identity; "
            "the command fails closed")
    if asset.get("entry_kind") != "E3_FADE_R1":
        raise Slice2Blocked(
            "FADE_CANDIDATE_ENTRY_KIND_NOT_R1",
            "SS2.7.1:the candidate asset entry_kind must be "
            "E3_FADE_R1; an R2-period structural result may "
            "not serve as the confirmation proposal")
    if asset.get("direct_candidate_eligible") is not True:
        raise Slice2Blocked(
            "FADE_HANDOVER_GUARD_FAILED",
            "SS2.7.1:handover guard 2: "
            "direct_candidate_eligible must be exactly True")
    if asset.get("required_next_step") != \
            "HANDOVER_R1_CANDIDATE_TO_AP_R11B":
        raise Slice2Blocked(
            "FADE_HANDOVER_GUARD_FAILED",
            "SS2.7.1:handover guard 3: required_next_step "
            "must be HANDOVER_R1_CANDIDATE_TO_AP_R11B")
    if asset.get("formal_fade_confirmed") is not False or \
            asset.get("live_exit_applied") is not False:
        raise Slice2Blocked(
            "FADE_HANDOVER_GUARD_FAILED",
            "SS2.7.1:handover guard 4: formal_fade_confirmed "
            "and live_exit_applied must both be exactly False")
    if asset.get("mainline_id") != mainline_id or \
            asset.get("live_snapshot_version") != \
            live_snapshot_version or \
            asset.get("scope_version") != scope_version:
        raise Slice2Blocked(
            "FADE_CANDIDATE_VERSION_BINDING_MISMATCH",
            "SS2.7.1:handover guard 5: the candidate asset "
            "mainline_id / live_snapshot_version / "
            "scope_version must exactly equal the target "
            "mainline and the parent section versions")
    try:
        _recomputed_candidate_digest = \
            fade_candidate_content_digest(asset)
    except Exception as exc:
        # Round-13 fix batch 8 (7886681103 item 2): asset
        # content of an unencodable type is unreadable
        # content, converted to the code family.
        raise Slice2Blocked(
            "FADE_CANDIDATE_ASSET_UNREADABLE",
            "SS2.7.1:the M09 candidate content is "
            f"unreadable ({type(exc).__name__}: {exc}); the "
            "command fails closed") from exc
    if _recomputed_candidate_digest != candidate_digest:
        raise Slice2Blocked(
            "FADE_CANDIDATE_DIGEST_MISMATCH",
            "SS2.7.1:handover guard 6: the recomputed "
            "candidate content digest diverges from the "
            "proposal candidate_digest; the proposal is not "
            "bound to this fixed asset content")


def _verify_baseline_scope_assets(service, spec):
    """Registration-time baseline Scope source verification
    (SS2.6.2; Codex round-2 R2-04 increment, round-13 fix
    batch 7): every constructed baseline SCOPE_RECORD's
    source_digest and root_member_mapping_ref are verified
    against the fixed asset resolved through the service's
    fixed-asset port -- digest recompute, mapping binding,
    member-set equality and the as-of / cutoff pair.  The
    registrar raises CmdContractError (its own error type);
    the planner leg raises Slice2Blocked through
    _verify_scope_source_asset for the same checks."""
    records = [r for r in (spec.get("records") or [])
               if isinstance(r, dict)
               and r.get("record_kind") == "SCOPE_RECORD"]
    if not records:
        return
    port = getattr(service, "_fixed_asset_port", None)
    if port is None:
        raise CmdContractError(
            "SS2.6.2:no fixed-asset port is bound; baseline "
            "Scope source assets cannot be verified and the "
            "initialization fails closed (Codex round-2 "
            "R2-04)")
    for record in records:
        try:
            asset = port(record["source_asset_ref"],
                         record["source_version_ref"])
        except CmdContractError:
            raise
        except Exception as exc:
            # Round-13 fix batch 8 (7886681103 item 2): the
            # baseline leg converts port failures to its own
            # error type carrying the UNREADABLE code family.
            raise CmdContractError(
                "SCOPE_SOURCE_ASSET_UNREADABLE:SS2.6.2:the "
                "fixed-asset port raised "
                f"{type(exc).__name__} reading a baseline "
                "Scope source asset; the initialization "
                "fails closed") from exc
        if asset is None:
            raise CmdContractError(
                "SS2.6.2:the fixed Scope source asset "
                f"{record['source_asset_ref']!r}@"
                f"{record['source_version_ref']!r} of a "
                "baseline Scope record was never stored; the "
                "initialization fails closed")
        if not isinstance(asset, dict) or \
                asset.get("asset_ref") != \
                record["source_asset_ref"] or \
                asset.get("version_ref") != \
                record["source_version_ref"]:
            raise CmdContractError(
                "SS2.6.2:the resolved Scope source asset "
                "content does not carry its own (asset_ref, "
                "version_ref) identity; the initialization "
                "fails closed")
        try:
            _baseline_recomputed = scope_asset_content_digest(
                asset)
        except CmdContractError:
            raise
        except Exception as exc:
            raise CmdContractError(
                "SCOPE_SOURCE_ASSET_UNREADABLE:SS2.6.2:the "
                "baseline Scope source asset content is "
                f"unreadable ({type(exc).__name__}: {exc}); "
                "the initialization fails closed") from exc
        if _baseline_recomputed != record["source_digest"]:
            raise CmdContractError(
                "SS2.6.2:the recomputed Scope source asset "
                "digest diverges from the baseline Scope "
                "record source_digest; the record is not "
                "bound to this fixed asset content")
        if asset.get("root_member_mapping_ref") != \
                record["root_member_mapping_ref"]:
            raise CmdContractError(
                "SS2.6.2:the Scope source asset "
                "root_member_mapping_ref differs from the "
                "baseline Scope record's")
        if set(asset.get("member_root_ids") or ()) != \
                set(record["member_root_ids"]) or \
                set(asset.get("member_stock_ids") or ()) != \
                set(record["member_stock_ids"]):
            raise CmdContractError(
                "SS2.6.2:the Scope source asset member sets "
                "differ from the baseline Scope record's")
        if asset.get("source_as_of") != \
                record["source_as_of"] or \
                asset.get("source_cutoff_at") != \
                record["source_cutoff_at"]:
            raise CmdContractError(
                "SS2.6.2:the Scope source asset as-of / "
                "cutoff pair differs from the baseline Scope "
                "record's")


def _scope_source_fields(typed):
    """The six SS2.6.1 ScopeRecord source fields, read flat
    from the typed payload (fix round 5 item 1: the payload
    carries the six fields flat plus canonical_subject_key;
    the nested ScopeChangeDraft form is a registered follow-up
    outside this batch) with their per-field design guards:
    non-blank fixed refs (fix round 6 item 5), no implicit
    ``latest`` version token,
    a 64-hex digest, and aware as_of <= cutoff moments."""
    asset_ref = _req_str(typed, "source_asset_ref")
    version_ref = _req_str(typed, "source_version_ref")
    if version_ref.strip().lower() == "latest":
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED",
            "SS2.6.1:source_version_ref must be a fixed "
            "version; the implicit token 'latest' is forbidden")
    digest = _req_str(typed, "source_digest")
    if len(digest) != 64 or any(
            c not in "0123456789abcdefABCDEF" for c in digest):
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED",
            "SS2.6.1:source_digest must be a 64-hex SHA-256 "
            "digest")
    as_of_raw = typed.get("source_as_of")
    cutoff_raw = typed.get("source_cutoff_at")
    if as_of_raw is None or cutoff_raw is None:
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MISSING",
            "SS2.6.1:typed_payload.source_as_of / "
            "source_cutoff_at")
    as_of = _aware_moment(as_of_raw, "source_as_of")
    cutoff = _aware_moment(cutoff_raw, "source_cutoff_at")
    if as_of > cutoff:
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED",
            "SS2.6.1:source_as_of must be <= source_cutoff_at")
    mapping_ref = _req_str(typed, "root_member_mapping_ref")
    # Fix round 6 item 5: the three fixed refs must be
    # non-BLANK, not merely non-empty -- the baseline side
    # refuses a whitespace-only ref (_require_nonblank_str)
    # and the payload side now matches it exactly, so a
    # pure-whitespace ref can no longer land in a Scope body.
    for _ref_name, _ref_value in (
            ("source_asset_ref", asset_ref),
            ("source_version_ref", version_ref),
            ("root_member_mapping_ref", mapping_ref)):
        if not _ref_value.strip():
            raise Slice2Blocked(
                "PAYLOAD_FIELD_MALFORMED",
                f"SS2.6.1:typed_payload.{_ref_name} must be "
                "non-blank")
    return {
        "source_asset_ref": asset_ref,
        "source_version_ref": version_ref,
        "source_digest": digest,
        "source_as_of": as_of_raw,
        "source_cutoff_at": cutoff_raw,
        "root_member_mapping_ref": mapping_ref,
    }


def _canonical_subject_key(typed):
    """SS2.5.1 / SS3.1.3: canonical_subject_key is a required
    non-blank payload field (the M08 proposal's
    representative_root_id); its membership guards are
    command-specific and live in the ESTABLISH / RESTART
    planners."""
    key = _req_str(typed, "canonical_subject_key")
    if not key.strip():
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED",
            "SS2.5.1:canonical_subject_key must be non-blank")
    return key


def _plan_registry_scope(*, state, typed, business_date, mainline_id,
                         cycle_id, scope_version, is_live=True,
                         identity_status=None):
    roots = _refs(typed, "member_root_ids")
    stocks = _refs(typed, "member_stock_ids")
    # Fix round 7 group 4 (payload entrance): a member id
    # carrying the "|" QualificationKey separator is refused
    # here, where the Scope member set is born -- the round-6
    # shape admitted such a member, every later ADMIT of it
    # then built a separator-carrying key, and the command
    # died at the apply-time projection insert with a bare
    # contract error and a rolled-back transaction instead
    # of finalising BLOCKED at planning.
    if any("|" in member for member in roots + stocks):
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED",
            "SS2.6.1:member_root_ids / member_stock_ids "
            "must be free of the '|' QualificationKey "
            "separator")
    # SS2.5.1 / SS2.6.1 (fix round 5 item 1): the Registry body
    # is the design eight-field set -- canonical_subject_key in,
    # member_root_ids and business_effective_date out (the Root
    # set lives only on the Scope body; the business date lives
    # on as valid_from / valid_to) -- and the Scope body is the
    # design fifteen-field set with the six source fields and
    # valid_from = the command business date, valid_to None.
    registry_body = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": mainline_id,
        "canonical_subject_key": _canonical_subject_key(typed),
        "identity_cycle_id": cycle_id,
        "identity_status": identity_status,
        "is_live": is_live,
        "valid_from": business_date,
        "valid_to": None,
        "current_scope_version": scope_version,
    }
    source_fields = _scope_source_fields(typed)
    scope_body = {
        "record_kind": "SCOPE_RECORD",
        "mainline_id": mainline_id,
        "identity_cycle_id": cycle_id,
        "scope_version": scope_version,
        "member_root_ids": list(roots),
        "member_stock_ids": list(stocks),
        "scope_members_verified": True,
        "member_overrides": [],
        **source_fields,
        "valid_from": business_date,
        "valid_to": None,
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


def _root_grid_blocked(verdict):
    """Map an SS10.4 grid verdict to the deterministic BLOCKED
    failure for the execution planners (slice-2 fix round item 1)."""
    status = verdict["status"]
    if status == "UNKNOWN_BLOCKED":
        return Slice2Blocked(
            "ROOT_GRID_BASELINE_MISSING",
            "SS10.4:baseline historical_identity_root_sets missing; "
            "ESTABLISH/RESTART fail closed UNKNOWN/BLOCKED")
    if status == "HELD_UB17":
        return Slice2Blocked(
            "ROOT_GRID_UB17_HELD",
            f"SS10.4:{verdict['diagnostic']}; a Root shared with a "
            "Live identity or an approved-unexecuted establish / "
            "restart command is forbidden (UB-17)")
    if status == "HELD_UB18":
        return Slice2Blocked(
            "ROOT_GRID_UB18_HELD",
            "SS10.4:non-same-set historical Root overlap stays HELD "
            "under UB-18")
    return Slice2Blocked(
        "ROOT_GRID_VERDICT_UNEXPECTED", f"SS10.4:{status}")


def _plan_establish(ctx):
    typed, state = ctx["typed"], ctx["state"]
    queue_roots = _refs(typed, "root_identity_refs")
    member_roots = _refs(typed, "member_root_ids")
    if queue_roots != member_roots:
        raise Slice2Blocked(
            "ROOT_SET_BINDING_MISMATCH",
            "SS10.4/SS2.6.1:the checked Root set "
            "(root_identity_refs) must exactly equal the persisted "
            "Scope member set (member_root_ids); an unbound pair "
            "fails closed")
    # SS3.1.3(1) (fix round 5 item 1): the ESTABLISH canonical
    # subject key is the M08 proposal's representative root and
    # must be a member of the established Root set.
    subject_key = _canonical_subject_key(typed)
    if subject_key not in member_roots:
        raise Slice2Blocked(
            "CANONICAL_SUBJECT_KEY_NOT_IN_ROOTS",
            "SS3.1.3:ESTABLISH canonical_subject_key must be "
            "a member of member_root_ids (the M08 proposal "
            "representative_root_id)")
    verdict = evaluate_root_grid(
        ctx["store"], ctx["binding_digest"], root_refs=queue_roots,
        exclude_command_id=ctx["command_id"],
        exclude_group_id=ctx.get("command_group_id"))
    if verdict["status"] == "RESTART_SAME_SET":
        raise Slice2Blocked(
            "ROOT_GRID_SAME_SET_USE_RESTART",
            "SS10.4:a Root set identical to a historical set must "
            "enter through RESTART_MAINLINE, not ESTABLISH_MAINLINE")
    if verdict["status"] != "NEW":
        raise _root_grid_blocked(verdict)
    mainline_id = _req_str(typed, "mainline_id")
    if mainline_id in state["registry"]:
        raise Slice2Blocked(
            "MAINLINE_ALREADY_REGISTERED",
            f"SS2.5:{mainline_id} already has a REGISTRY_RECORD")
    cycle_id = _opt_str(typed, "identity_cycle_id") or \
        f"{mainline_id}:cycle-1"
    scope_version = f"scope:{mainline_id}:{cycle_id}:v1"
    # SS2.6.2 (Codex round-2 R2-04; round-13 fix batch 7): the
    # fixed Scope source asset is verified in-lock against the
    # draft at this production entrance -- digest recompute,
    # member-set equality, mapping ref and as-of / cutoff
    # binding; any failure BLOCKS the whole command.  (The
    # verification lives in the two production planners, not
    # in the pure _plan_registry_scope builder.)
    _verify_scope_source_asset(
        ctx.get("fixed_asset_port"),
        source_fields=_scope_source_fields(typed),
        roots=_refs(typed, "member_root_ids"),
        stocks=_refs(typed, "member_stock_ids"))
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
    # SS10.4 / C5.3: the restart Root set is mechanically extracted
    # (restart_root_ids, falling back to root_identity_refs) and
    # must EXACTLY equal the target's historical canonical set --
    # from the baseline entries when the target is a baseline-era
    # identity, else from the ledger-reduced Scope of its exited
    # cycle.  A changed Root set is UB-18 UNKNOWN/BLOCKED.
    queue_roots = _refs(typed, "restart_root_ids", required=False) or \
        _refs(typed, "root_identity_refs")
    member_roots = _refs(typed, "member_root_ids")
    if queue_roots != member_roots:
        raise Slice2Blocked(
            "ROOT_SET_BINDING_MISMATCH",
            "SS10.4/C5.3:restart_root_ids must exactly equal the "
            "initial Scope member_root_ids; an unbound pair fails "
            "closed")
    if mainline_id in root_sets:
        historical_roots = root_sets[mainline_id]
    else:
        old_scope = state["scopes"].get(mainline_id)
        if old_scope is None:
            raise Slice2Blocked(
                "ROOT_GRID_BASELINE_MISSING",
                "SS10.4:no historical Root set for the restart "
                "target in baseline or ledger Scope; fail-closed")
        # Fix round 11 (self-audit sweep): the fourth read
        # of a persisted Scope member_root_ids -- the grid
        # legs above reject a tampered set first on the
        # production path, and this planner read goes through
        # the same reader so no bare tuple() normalisation
        # survives anywhere a persisted Root set is consumed.
        historical_roots = _root_id_tuple(
            old_scope.get("member_root_ids"),
            "the restart target Scope member_root_ids")
    if queue_roots != tuple(historical_roots):
        raise Slice2Blocked(
            "ROOT_GRID_NOT_SAME_SET",
            "SS10.4/C5.3:RESTART requires restart_root_ids == the "
            "target historical canonical Root set; a changed Root "
            "set is UB-18 UNKNOWN/BLOCKED")
    # SS3.1.3(2) (fix round 5 item 1; fix round 6 item 2): the
    # RESTART canonical subject key must sit inside
    # restart_root_ids and must equal the original identity's
    # canonical_subject_key.  The design requires consistency
    # with the original identity, full stop: a prior body whose
    # canonical_subject_key is missing / None / blank fails
    # closed -- the round-5 shape skipped the divergence guard
    # entirely for such a body (a self-added field-absence
    # exemption), so any in-roots key could silently change the
    # subject of a legacy-shaped identity.
    subject_key = _canonical_subject_key(typed)
    if subject_key not in queue_roots:
        raise Slice2Blocked(
            "CANONICAL_SUBJECT_KEY_NOT_IN_ROOTS",
            "SS3.1.3:RESTART canonical_subject_key must be a "
            "member of restart_root_ids")
    _old_subject_key = old.get("canonical_subject_key")
    if type(_old_subject_key) is not str or \
            not _old_subject_key.strip():
        raise Slice2Blocked(
            "CANONICAL_SUBJECT_KEY_ORIGINAL_MISSING",
            "SS3.1.3:RESTART requires the original identity to "
            "carry a canonical_subject_key; a prior Registry "
            "body without one (missing / None / blank) fails "
            "closed -- there is no field-absence exemption")
    if subject_key != _old_subject_key:
        raise Slice2Blocked(
            "CANONICAL_SUBJECT_KEY_DIVERGENCE",
            "SS3.1.3:RESTART canonical_subject_key must equal "
            "the original identity's canonical_subject_key; a "
            "changed subject is a different identity")
    # Fix round 3 item 3 (SS2.5.2): the reduced record's
    # identity_status must sit inside the closed set, and the
    # baseline historical entry for the same cycle must agree
    # with it -- a baseline pairing a void entry with a confirmed
    # record (or the reverse) must never let the target slip
    # past the UB-06 gate on one side's say-so alone.
    _old_status = old.get("identity_status")
    if _old_status not in ("confirmed", "void_duplicate", None):
        raise Slice2Blocked(
            "IDENTITY_STATUS_OUT_OF_SET",
            "SS2.5.2:identity_status outside the closed set "
            "{confirmed, void_duplicate, None}")
    for _entry in _historical_entries(baseline_row) or []:
        if _entry["mainline_id"] == mainline_id and \
                _entry["identity_cycle_id"] == \
                old["identity_cycle_id"]:
            if _entry.get("identity_status") != _old_status:
                raise Slice2Blocked(
                    "IDENTITY_STATUS_DIVERGENCE",
                    "SS2.5.2:the baseline historical entry and "
                    "the reduced REGISTRY record disagree on "
                    "identity_status for the restart target; "
                    "fail-closed")
            if _entry.get("identity_status") == "void_duplicate":
                raise Slice2Blocked(
                    "RESTART_VOID_DUPLICATE",
                    "SS2.5.2/UB-06:a void_duplicate identity can "
                    "never be restarted (Contract L88)")
    # Contract L88 / UB-06 (fix round 2 group 1): a void_duplicate
    # identity is permanently barred from RESTART -- the same Root
    # set re-establishing under it stays UNKNOWN/BLOCKED.
    if _old_status == "void_duplicate":
        raise Slice2Blocked(
            "RESTART_VOID_DUPLICATE",
            "SS2.5.2/UB-06:a void_duplicate identity can never be "
            "restarted (Contract L88)")
    # Fix round 3 item 3 (SS2.5.2, design L493 / L652): RESTART
    # requires a confirmed stock identity, or -- in an ISOLATED
    # environment only -- an isolated cmd-test- identity whose
    # status stays None.  Any other status fails closed; the
    # formal environment never admits a None status or a
    # cmd-test- prefix.
    if _old_status != "confirmed" and not (
            _old_status is None
            and ctx["environment_kind"] == "ISOLATED"
            and mainline_id.startswith("cmd-test-")):
        raise Slice2Blocked(
            "RESTART_IDENTITY_NOT_CONFIRMED",
            "SS2.5.2:RESTART requires identity_status confirmed "
            "(formal / stock) or an isolated cmd-test- identity "
            "with status None in an ISOLATED environment")
    # Contract L88 (fix round 2 group 1): an unreleased
    # LIVE_EXITED_POOL_PENDING for the target mainline bars
    # RESTART until the pending pool segments are resolved.
    for registration in ctx["active_intermediates"]:
        if registration["state_kind"] == \
                "LIVE_EXITED_POOL_PENDING" and \
                registration["mainline_id"] == mainline_id:
            raise Slice2Blocked(
                "RESTART_LIVE_EXITED_POOL_PENDING",
                "SS2.5.2/Contract L88:RESTART is BLOCKED while an "
                "unreleased LIVE_EXITED_POOL_PENDING intermediate "
                "state exists for the target mainline")
    # Symmetric guard (C5.3): against every OTHER Live identity,
    # every other historical identity and every approved-unexecuted
    # establish/restart command, excluding the target's own history,
    # this command itself and its group members.
    verdict = evaluate_root_grid(
        ctx["store"], ctx["binding_digest"], root_refs=queue_roots,
        exclude_command_id=ctx["command_id"],
        exclude_group_id=ctx.get("command_group_id"),
        exclude_mainline_id=mainline_id)
    if verdict["status"] not in ("NEW", "RESTART_SAME_SET"):
        raise _root_grid_blocked(verdict)
    cycle_id = _req_str(typed, "identity_cycle_id")
    if cycle_id == old["identity_cycle_id"]:
        raise Slice2Blocked(
            "IDENTITY_CYCLE_REUSED",
            "SS10.4:a restart opens a NEW identity_cycle_id")
    scope_version = f"scope:{mainline_id}:{cycle_id}:v1"
    # SS2.6.2 (Codex round-2 R2-04; round-13 fix batch 7): the
    # fixed Scope source asset is verified in-lock at this
    # production entrance, exactly as in _plan_establish.
    _verify_scope_source_asset(
        ctx.get("fixed_asset_port"),
        source_fields=_scope_source_fields(typed),
        roots=_refs(typed, "member_root_ids"),
        stocks=_refs(typed, "member_stock_ids"))
    registry_body, scope_body = _plan_registry_scope(
        state=state, typed=typed,
        business_date=ctx["business_date"], mainline_id=mainline_id,
        cycle_id=cycle_id, scope_version=scope_version,
        identity_status=_old_status)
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
    # SS2.7.1 (Codex round-2 R2-04; round-13 fix batch 7): the
    # fixed M09 candidate asset is verified in-lock through
    # the fixed-asset port -- fixed version (never "latest"),
    # entry_kind E3_FADE_R1, the six handover guards item by
    # item, and the content-digest binding to the immutable
    # proposal -- before the fade body is born.
    _verify_fade_candidate_asset(
        ctx,
        candidate_asset_ref=_req_str(typed, "candidate_asset_ref"),
        candidate_version_ref=_req_str(
            typed, "candidate_version_ref"),
        candidate_digest=candidate_digest,
        mainline_id=mainline_id,
        live_snapshot_version=registry_version,
        scope_version=scope["scope_version"])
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
    # Fix round 3 item 2: the plan body is the FULL planner
    # field set of the persisted registration (design fractal
    # table, CONFIRM_FADE row): the seven draft-determined fields
    # bind exactly, the six lock-derived fields ride along under
    # their lock names.
    reg_body = {
        "record_kind": "INTERMEDIATE_STATE_REGISTRATION",
        "intermediate_state_id": registration["intermediate_state_id"],
        "state_kind": "FADE_CONFIRMED_NOT_EXITED",
        "mainline_id": mainline_id,
        "identity_cycle_id": cycle_id,
        "environment_binding": ctx["binding_digest"],
        "affected_consumer_scopes":
            registration["affected_consumer_scopes"],
        "lineage_root_command_ref":
            registration["lineage_root_command_ref"],
        "origin_command_ref": registration["origin_command_ref"],
        "origin_correction_command_ref":
            registration["origin_correction_command_ref"],
        "related_event_refs": registration["related_event_refs"],
        "release_condition": "EXIT_LIVE_APPLIED",
        "created_at": registration["created_at"].isoformat(),
        "registration_digest": registration["registration_digest"],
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
    # Fix round 9 (C leg): the element guard beside the
    # container guard -- an unhashable or non-string element
    # is a malformed payload (Slice2Blocked), never a bare
    # TypeError from the set(declared) comparison below.
    if any(type(segment_id) is not str
           for segment_id in declared):
        raise Slice2Blocked(
            "PAYLOAD_FIELD_MALFORMED",
            "SS2.11.1:active_pool_segment_ids")
    if {s["qualification_segment_id"] for s in p_active} != set(declared):
        raise Slice2Blocked(
            "ACTIVE_POOL_SET_MISMATCH",
            "SS2.13.2:the declared P_active set must equal the "
            "in-lock reduced active MAINLINE pool set")
    # Round-13 fix batch 8 (7886550728 item 2): the duplicate
    # presence guard the fade and annotation planners already
    # carry (FADE_ALREADY_CONFIRMED / ANNOTATION_ALREADY_PRESENT)
    # was missing here -- a baseline that already carries a
    # LIVE_EXIT_EVENT for this cycle while its Registry record
    # still reads Live let a second EXIT_LIVE apply and
    # silently replace the baseline exit in the reduction.
    # The frozen text names no literal code for this guard;
    # LIVE_EXIT_ALREADY_PRESENT is SELF-CHOSEN, same shape as
    # its two siblings.  The guard sits after the payload
    # shape guards, before any write-set construction.
    if (mainline_id, cycle_id) in state["exits"]:
        raise Slice2Blocked(
            "LIVE_EXIT_ALREADY_PRESENT",
            "SS2.7.2:a LIVE_EXIT_EVENT for "
            f"{mainline_id} / {cycle_id} is already in force "
            "(initialization baseline or ledger); a second "
            "EXIT_LIVE for the same identity cycle fails "
            "closed")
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
    registry_body = strip_record_header(state["registry"][mainline_id])
    # SS2.5.1 / SS2.6.1 exit value rules (fix round 5 item 1):
    # the exited Registry body keeps its valid_from, gains
    # valid_to = the exit business date and loses its current
    # scope version; the companion Scope body gains the same
    # valid_to (its valid_from likewise stands).
    registry_body["is_live"] = False
    registry_body["valid_to"] = ctx["business_date"]
    registry_body["current_scope_version"] = None
    scope_body = strip_record_header(state["scopes"][mainline_id])
    scope_body["valid_to"] = ctx["business_date"]
    # SS2.11.1 derivation order (slice-2 fix round item 2):
    # REGISTRY_RECORD, SCOPE_RECORD, LIVE_EXIT_EVENT, then the
    # conditional items.  Plan events / effect_refs follow the same
    # order so the apply-stage full-equality check can bind them.
    events = [
        ("REGISTRY_LIVE_IDENTITY", ("REGISTRY_LIVE_IDENTITY",
                                    (mainline_id,)),
         "REGISTRY_RECORD", "UPDATE", registry_body),
        ("LIVE_SCOPE", ("LIVE_SCOPE", (mainline_id,)),
         "SCOPE_RECORD", "UPDATE", scope_body),
        ("FORMAL_FADE_CMD", ("FORMAL_FADE_CMD", (mainline_id, cycle_id)),
         "LIVE_EXIT_EVENT", "CREATE", exit_body),
    ]
    effect_refs = [
        ("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY", mainline_id,
         ("REGISTRY_LIVE_IDENTITY", (mainline_id,))),
        ("SCOPE_RECORD", "LIVE_SCOPE", scope_body["scope_version"],
         ("LIVE_SCOPE", (mainline_id,))),
        ("LIVE_EXIT_EVENT", "FORMAL_FADE_CMD", live_exit_event_id,
         ("FORMAL_FADE_CMD", (mainline_id, cycle_id))),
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
            # Fix round 3 item 2: full planner field set, as
            # in _plan_confirm_fade.
            reg_body = {
                "record_kind": "INTERMEDIATE_STATE_REGISTRATION",
                "intermediate_state_id":
                    registration["intermediate_state_id"],
                "state_kind": "LIVE_EXITED_POOL_PENDING",
                "mainline_id": mainline_id,
                "identity_cycle_id": cycle_id,
                "environment_binding": ctx["binding_digest"],
                "affected_consumer_scopes":
                    registration["affected_consumer_scopes"],
                "lineage_root_command_ref":
                    registration["lineage_root_command_ref"],
                "origin_command_ref":
                    registration["origin_command_ref"],
                "origin_correction_command_ref":
                    registration["origin_correction_command_ref"],
                "related_event_refs":
                    registration["related_event_refs"],
                "release_condition": "POOL_QUALIFICATIONS_RESOLVED",
                "created_at": registration["created_at"].isoformat(),
                "registration_digest":
                    registration["registration_digest"],
            }
            # SS2.13.1 (slice-2 fix round item 2): the
            # LIVE_EXITED_POOL_PENDING registration event lives in
            # REGISTRY_LIVE_IDENTITY, the state kind's bound domain.
            events.append((
                "REGISTRY_LIVE_IDENTITY",
                ("REGISTRY_LIVE_IDENTITY", (mainline_id, cycle_id)),
                "INTERMEDIATE_STATE_REGISTRATION", "CREATE", reg_body))
            effect_refs.append((
                "INTERMEDIATE_STATE_REGISTRATION",
                "REGISTRY_LIVE_IDENTITY",
                registration["intermediate_state_id"],
                ("REGISTRY_LIVE_IDENTITY", (mainline_id, cycle_id))))
            plan["intermediates_add"] = [registration]
    else:
        plan["projections_delete"] = list(p_active)
        for segment in p_active:
            pool_exit_id = _uid("pexit")
            pool_body = {
                "record_kind": "POOL_EXIT_EVENT",
                "pool_exit_event_id": pool_exit_id,
                "qualification_segment_id":
                    segment["qualification_segment_id"],
                "qualification_key": dict(
                    segment["qualification_key"]),
                "exit_trade_date": ctx["business_date"],
                "exit_reason": "EXIT_MAINLINE_NON_FADE_LIVE_EXIT",
                "related_fade_event_ref": None,
                "related_live_exit_event_ref": live_exit_event_id,
                "correction_ref": None,
            }
            events.append((
                "ACTIVE_POOL_T_MINUS_1",
                ("ACTIVE_POOL_T_MINUS_1", _segment_key(segment)),
                "POOL_EXIT_EVENT", "CREATE", pool_body))
            effect_refs.append((
                "POOL_EXIT_EVENT", "ACTIVE_POOL_T_MINUS_1", pool_exit_id,
                ("ACTIVE_POOL_T_MINUS_1", _segment_key(segment))))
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
    # SS2.9.3 / SS7.3 step 6 (slice-2 fix round item 4, ruling on
    # pending item 7): the business effective date of every role
    # command is verified against the M01 read_calendar FIXED
    # reference (trade_calendar:SSE) through the injected calendar
    # port.  No port, a different calendar reference, or a
    # non-trading day is BLOCKED; the payload's own prev_trading_day
    # self-report is never trusted (REPLACE compares it against the
    # calendar truth below).
    calendar = ctx.get("calendar")
    if calendar is None:
        raise Slice2Blocked(
            "CALENDAR_REF_MISSING",
            "SS2.9.3:the M01 read_calendar fixed reference is not "
            "supplied to this service; role commands fail closed, "
            "never derived from natural days")
    if typed.get("trading_calendar_ref") != "trade_calendar:SSE":
        raise Slice2Blocked(
            "CALENDAR_REF_MISSING",
            "SS2.9.3:typed_payload.trading_calendar_ref must name "
            "the pinned M01 reference trade_calendar:SSE")
    calendar_day = calendar(business_date)
    if calendar_day is None or calendar_day[0] is not True:
        raise Slice2Blocked(
            "BUSINESS_DATE_NOT_TRADING_DAY",
            f"SS2.9.3:{business_date} is not a trading day in the "
            "pinned M01 calendar (trade_calendar:SSE)")
    ctx["calendar_prev"] = calendar_day[1]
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
        if prev_day != ctx.get("calendar_prev"):
            raise Slice2Blocked(
                "PREV_TRADING_DAY_MISMATCH",
                "SS2.9.3:the payload prev_trading_day self-report "
                f"({prev_day}) does not equal the pinned M01 "
                f"calendar prev_trading_day({business_date}) = "
                f"{ctx.get('calendar_prev')}; the calendar is the "
                "only truth, the self-report is never written")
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
        # Fix round 7 group 4 (payload entrance): the two
        # free-form QualificationKey fields are refused at
        # planning when they carry the "|" projection
        # separator -- domain_type and path_id are closed sets
        # below, separator-free by construction.  The round-6
        # shape let a separator-carrying member through the
        # Scope membership check (the member itself carried
        # the separator, admitted by the unguarded ESTABLISH
        # entrance) and the command died at the apply-time
        # projection insert with a bare contract error and a
        # rolled-back transaction instead of finalising
        # BLOCKED here.
        if "|" in stock_id or "|" in mainline_id:
            raise Slice2Blocked(
                "PAYLOAD_FIELD_MALFORMED",
                "SS2.10.1:stock_id / domain_id must be free "
                "of the '|' QualificationKey separator")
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
            if _segment_key(segment) == key:
                raise Slice2Blocked(
                    "POOL_SEGMENT_ALREADY_ACTIVE",
                    "SS2.10.2:one active segment per QualificationKey")
        # Fix round 7 group 1: the previous segment is read
        # through the shared _previous_exited_segment rule, so
        # the planned body can never disagree with the
        # derivation context on a same-day entry-date tie.
        previous_id = _previous_exited_segment(
            state["pool_segments"], key, state["pool_exits"])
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
            "qualification_key": {
                "stock_id": stock_id,
                "domain_type": domain_type,
                "domain_id": mainline_id,
                "path_id": path_id},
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
    if segment["qualification_key"]["domain_type"] == \
            "INDEPENDENT_TWO_BOARD":
        raise Slice2Blocked(
            "UB15_INDEPENDENT_TWO_BOARD_BLOCKED",
            "SS2.10.4:independent two-board exits are NOT_COVERED "
            "in the first period (UB-15 / UB-13)")
    if segment["qualification_key"]["domain_type"] == "MAINLINE":
        # SS2.2.6 per-command precondition table (design line 505;
        # slice-2 fix round item 8): while the segment's mainline
        # cycle sits in FADE_CONFIRMED_NOT_EXITED, no per-stock
        # EXIT_POOL may run -- the pool stays frozen until
        # EXIT_LIVE disposes of the cycle (the LIVE_EXITED_POOL_
        # PENDING state, once registered, expressly allows the
        # compliant exits that resolve it).
        for registration in ctx["active_intermediates"]:
            if registration["state_kind"] == \
                    "FADE_CONFIRMED_NOT_EXITED" and \
                    registration["mainline_id"] == \
                    segment["qualification_key"]["domain_id"] and \
                    registration["identity_cycle_id"] == \
                    segment["identity_cycle_id"]:
                raise Slice2Blocked(
                    "POOL_EXIT_WHILE_FADE_CONFIRMED_NOT_EXITED",
                    "SS2.2.6:EXIT_POOL is BLOCKED while the target "
                    "mainline is FADE_CONFIRMED_NOT_EXITED; pool "
                    "exits wait for EXIT_LIVE")
    key = _segment_key(segment)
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
            (segment["qualification_key"]["domain_id"],
             segment["identity_cycle_id"]))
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
        "qualification_key": dict(segment["qualification_key"]),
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
        "projections_delete": [segment],
        "mainline_id": segment["qualification_key"]["domain_id"],
        "cycle_id": segment["identity_cycle_id"],
    }
    remaining = [s for s in _active_pool_segments(
        state, mainline_id=segment["qualification_key"]["domain_id"],
        cycle_id=segment["identity_cycle_id"])
        if s["qualification_segment_id"] != segment_id]
    if not remaining:
        plan["release_pending_for"] = (
            segment["qualification_key"]["domain_id"],
            segment["identity_cycle_id"])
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


def _record_object_key(body):
    kind = body["record_kind"]
    if kind in ("REGISTRY_RECORD", "SCOPE_RECORD"):
        return (body["mainline_id"],)
    if kind in ("FADE_CONFIRMATION_EVENT", "LIVE_EXIT_EVENT",
                "MAINLINE_ANNOTATION"):
        return (body["mainline_id"], body["identity_cycle_id"])
    if kind in ("ROLE_CHANGE_EVENT", "ROLE_TENURE"):
        return (body["mainline_id"], body["identity_cycle_id"],
                body["role_type"])
    if kind == "POOL_QUALIFICATION_RECORD":
        qk = body["qualification_key"]
        return (qk["stock_id"], qk["domain_type"], qk["domain_id"],
                qk["path_id"])
    return (body.get("mainline_id"),)


_ROLE_DOMAIN_SLOTS = ("FORMAL_LEADER", "FORMAL_ZHONGJUN")
_ROLE_DOMAINS = ("PRIOR_ROLE_T_MINUS_1", "SAME_DAY_ROLE_AS_OF_T")



_UTC8 = timezone(timedelta(hours=8))
_IMPLICIT_REF_TOKENS = frozenset(
    {"latest", "current", "newest", "head", "default", "*"})
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_T_MINUS_1_DOMAINS = ("PRIOR_ROLE_T_MINUS_1", "ACTIVE_POOL_T_MINUS_1")


def _local_date8(value):
    """The UTC+8 local ISO date of an aware datetime or an ISO
    datetime string, or None when the value carries no usable
    aware timestamp."""
    if isinstance(value, datetime):
        moment = value
    elif type(value) is str and value:
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is None or moment.utcoffset() is None:
        return None
    return moment.astimezone(_UTC8).date().isoformat()


def _parse_aware_iso(value):
    """Parse an ISO datetime string to an aware datetime, or
    None when unparseable or naive (SS2.2.1 observed_at guard)."""
    if type(value) is not str or not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None or moment.utcoffset() is None:
        return None
    return moment


def _is_implicit_ref(ref):
    """True when a fixed reference degenerates to an implicit
    token (SS2.2.1 / SS2.2.2: VERIFIED sources forbid `latest`
    and its sibling implicit tokens, whole or as a path
    segment)."""
    if type(ref) is not str or not ref:
        return True
    return any(part.strip().lower() in _IMPLICIT_REF_TOKENS
               for part in re.split(r"[:/]", ref))


def _registry_live_on(body, date_iso):
    """Was this RegistryRecord body's cycle live on date_iso?
    valid_from / valid_to delimit the cycle window (SS2.5.1:
    valid_to is the exit's business_effective_date, so the cycle
    is live strictly before it); a still-open window
    (valid_to None) defers to the body's current is_live."""
    valid_from = body.get("valid_from")
    if type(valid_from) is not str or valid_from > date_iso:
        return False
    valid_to = body.get("valid_to")
    if valid_to is not None:
        return valid_to > date_iso
    return body.get("is_live") is True


def _tenure_ended_by(body, date_iso, *, prior):
    """Has this tenure's end taken effect on or before date_iso?
    The test is CONJUNCTIVE (round-13 residual fix batch 2, R4):
    valid_to is the last active day (SS2.9.3), so an open tenure
    (valid_to None) has never ended; when an applied end stamp
    (revoked / ended cmd_applied_at, UTC+8 local date) is
    present and parseable, the stamp must ALSO say the end was
    applied by the section date -- the stamp alone never decides
    (a revocation applied early with a future business end date
    has not ended the tenure, and a backdated end applied today
    has not ended it at T-1).  For a T-1 (prior) reading the
    last active day must precede the T-1 date; for a same-day
    reading an end dated on the section date itself has taken
    effect."""
    return _tenure_ended_by_at(
        body, stamp_date_iso=date_iso, valid_date_iso=date_iso,
        prior=prior)


def _iso_date_or_none(value):
    """The value itself when it is a strict ISO calendar date
    (YYYY-MM-DD, round-trip equality), else None -- a
    lexicographic comparison against a malformed date string
    is never a date comparison (round-13 residual fix batch 3,
    supplementary group 4)."""
    if type(value) is not str or not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.isoformat() == value else None


def _validate_tenure_end_shapes(body):
    """Round-13 residual fix batch 4 (7882421478 item 6 +
    7882515475 item 4): the end-field shapes of a tenure body
    are validated IN PRESENCE, independently of whether the
    tenure has ended -- valid_to and the two business end
    dates must round-trip as strict ISO dates, and a non-None
    end applied stamp must be an aware ISO timestamp.  The
    batch-3 form validated these shapes only inside the ended
    test, so an ACTIVE body (valid_to None) carried a naive
    future revocation stamp or a malformed business end date
    straight through every leg.  The two failure codes are
    SELF-CHOSEN (no frozen literal covers these shapes)."""
    for field in ("valid_to", "revoked_or_replaced_trade_date",
                  "ended_trade_date"):
        value = body.get(field)
        if value is not None and \
                _iso_date_or_none(value) is None:
            raise Slice2Blocked(
                "ROLE_TENURE_END_DATE_MALFORMED",
                f"SS2.2.3:tenure {body.get('role_record_id')} "
                f"carries {field} {value!r}, which is not a "
                "strict ISO calendar date")
    for field in ("revoked_cmd_applied_at",
                  "ended_cmd_applied_at"):
        value = body.get(field)
        if value is not None and _local_date8(value) is None:
            raise Slice2Blocked(
                "ROLE_TENURE_END_STAMP_MALFORMED",
                f"SS2.2.3:tenure {body.get('role_record_id')} "
                f"carries {field} {value!r}, which is not an "
                "aware ISO timestamp")


def _tenure_ended_by_at(body, *, stamp_date_iso, valid_date_iso,
                        prior):
    """The conjunctive end test.  Both legs anchor on the SAME
    date -- the section's trade_date (the producing
    transaction's applied local date): the applied stamp says
    the ending command was applied by then, and the business
    valid_to says the business end date has been reached by
    then.  A backdated end applied today (valid_to = a past
    business date, stamp = today) takes effect in the envelope
    its application produces.  (Round-13 residual fix batch 3,
    supplementary group 2: the split-anchor form -- the
    valid_to leg read against the producing command's
    business_effective_date -- is withdrawn; it admitted a
    future-business-date end into the same-day envelope,
    violating TM-03.  Callers pass the one anchor for both
    legs; the two parameters remain so the anchor discipline
    is explicit at every call site.)

    Malformed shapes fail closed (supplementary group 4):
    valid_to and the anchors must be strict ISO dates, and a
    non-empty end stamp must be an aware ISO timestamp -- a
    malformed stamp is never silently ignored in favour of
    the valid_to leg, and a malformed revoked stamp never
    masks the ended leg."""
    _validate_tenure_end_shapes(body)
    valid_to = body.get("valid_to")
    if valid_to is None:
        return False
    if _iso_date_or_none(valid_to) is None or \
            _iso_date_or_none(stamp_date_iso) is None or \
            _iso_date_or_none(valid_date_iso) is None:
        raise Slice2Blocked(
            "ROLE_TENURE_END_DATE_MALFORMED",
            "SS2.2.3:tenure "
            f"{body.get('role_record_id')} carries valid_to "
            f"{valid_to!r}, or the section anchors "
            f"{stamp_date_iso!r} / {valid_date_iso!r} are not "
            "strict ISO dates; the end test fails closed, "
            "never by a lexicographic comparison")
    stamp_dates = []
    for field in ("revoked_cmd_applied_at",
                  "ended_cmd_applied_at"):
        stamp = body.get(field)
        if stamp is None:
            continue
        stamp_date = _local_date8(stamp)
        if stamp_date is None:
            raise Slice2Blocked(
                "ROLE_TENURE_END_STAMP_MALFORMED",
                "SS2.2.3:tenure "
                f"{body.get('role_record_id')} carries {field} "
                f"{stamp!r}, which is not an aware ISO "
                "timestamp; the end test fails closed, never "
                "by ignoring the stamp")
        stamp_dates.append(stamp_date)
    valid_ok = valid_to < valid_date_iso if prior \
        else valid_to <= valid_date_iso
    if stamp_dates:
        return stamp_dates[0] <= stamp_date_iso and valid_ok
    return valid_ok


# SS2.2.0 ObjectKey component arity per snapshot domain: the
# identity and Scope keys carry the mainline alone, the fade /
# annotation keys add the identity cycle, the role keys add the
# role type, and the pool key is the four-part qualification
# key.
_OBJECT_KEY_COMPONENT_COUNTS = {
    "REGISTRY_LIVE_IDENTITY": 1,
    "LIVE_SCOPE": 1,
    "FORMAL_FADE_CMD": 2,
    "FORMAL_ANNOTATION": 2,
    "SAME_DAY_ROLE_AS_OF_T": 3,
    "PRIOR_ROLE_T_MINUS_1": 3,
    "ACTIVE_POOL_T_MINUS_1": 4,
}


def _object_key_shape_error(okey, domain):
    """None when ``okey`` is a well-formed SS2.1 ObjectKey of
    ``domain``, else a refusal message (round-13 residual fix
    batch 2, R3): the field set is closed at exactly
    {domain, components}, the component count is the domain's
    SS2.2.0 arity, and every component is a non-blank string --
    a list component is a shape error here, never a bare
    TypeError from the canonical sort downstream."""
    if not isinstance(okey, dict):
        return "an ObjectKey is not a record"
    if set(okey) != {"domain", "components"}:
        return ("an ObjectKey carries fields outside the closed "
                "{domain, components} set (SS2.1)")
    if okey.get("domain") != domain:
        return ("an ObjectKey domain does not equal the "
                "envelope domain")
    components = okey.get("components")
    if not isinstance(components, (list, tuple)):
        return "ObjectKey components are not a list"
    expected = _OBJECT_KEY_COMPONENT_COUNTS.get(domain)
    if expected is None:
        return (f"snapshot domain {domain!r} is outside the "
                "closed SS2.2.0 domain set")
    if len(components) != expected:
        return (f"ObjectKey components for {domain} must number "
                f"exactly {expected} (SS2.2.0)")
    if any(type(c) is not str or not c.strip()
           or c != c.strip() for c in components):
        return ("ObjectKey components must be non-blank, "
                "whitespace-unpadded strings")
    return None


def _record_applied_identity(kind, body):
    """The record identity under which the reduction tracks a
    body's origin / last-change applied stamps (SS2.4 rule 3 /
    UB-12): the identity of the RECORD ITSELF (its cycle version
    for identity and Scope records, its own id for events and
    tenures), never the domain as a whole."""
    if kind == "REGISTRY_RECORD":
        return ("REGISTRY_RECORD", body.get("mainline_id"),
                body.get("identity_cycle_id"))
    if kind == "SCOPE_RECORD":
        return ("SCOPE_RECORD", body.get("mainline_id"),
                body.get("identity_cycle_id"),
                body.get("scope_version"))
    if kind == "FADE_CONFIRMATION_EVENT":
        return ("FADE_CONFIRMATION_EVENT",
                body.get("fade_event_id"))
    if kind == "LIVE_EXIT_EVENT":
        return ("LIVE_EXIT_EVENT", body.get("live_exit_event_id"))
    if kind == "MAINLINE_ANNOTATION":
        return ("MAINLINE_ANNOTATION", body.get("annotation_id"))
    if kind == "ROLE_TENURE":
        return ("ROLE_TENURE", body.get("role_record_id"))
    return None


def _require_applied_stamp_tuple(identity, stamps):
    """Validate one record_applied stamp tuple AS A WHOLE and
    return its (origin_date, last_change_date) local ISO
    dates (round-13 residual fix batch 5, Mira 7883564378):
    the tuple is the reduction's record of a record's ledger
    life, and BOTH elements must be usable aware timestamps.
    The batch-4 guards read each element under an explicit
    None exemption, so a tuple carrying a None element --
    (None, None) / (None, stamp) / (stamp, None) -- read as
    a fully stamped record and a stamp-less tenure entered
    the PRIOR records as VERIFIED_PRESENT, bypassing UB-13;
    a wrong-arity tuple or a bare non-tuple value escaped
    as a bare IndexError / TypeError.  A present tuple with
    any unusable element refuses with
    RECORD_APPLIED_STAMP_MALFORMED (the batch-4 SELF-CHOSEN
    code), exactly like a garbage stamp; an ABSENT tuple is
    a different case at every call site (baseline no-stamp)
    and never reaches this helper."""
    if not isinstance(stamps, (tuple, list)) or \
            len(stamps) != 2:
        raise Slice2Blocked(
            "RECORD_APPLIED_STAMP_MALFORMED",
            f"UB-12/SS2.4:record {identity} carries the "
            f"applied stamp value {stamps!r}, which is not "
            "an (origin, last-change) stamp pair; the "
            "applied gate fails closed, never open "
            "(round-13 residual fix batch 5; the code is "
            "SELF-CHOSEN)")
    origin_date = _local_date8(stamps[0])
    last_date = _local_date8(stamps[1])
    if origin_date is None or last_date is None:
        raise Slice2Blocked(
            "RECORD_APPLIED_STAMP_MALFORMED",
            f"UB-12/SS2.4:record {identity} carries the "
            f"applied stamp pair {stamps!r} with an "
            "unusable element; a half-stamped or "
            "stamp-less pair never reads as a stamped "
            "record (round-13 residual fix batch 5; the "
            "code is SELF-CHOSEN)")
    return origin_date, last_date


def _as_aware_dt(value):
    """Return an aware datetime from either an aware datetime object or
    an aware ISO datetime string, else None."""
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            return None
        return value
    return _parse_aware_iso(value)


def _extract_header_stamps(body, *, identity=None):
    """Read (origin_date, last_change_date) directly from a record's
    SS2.1 UnifiedFormalRecordHeader (replacing the retired ledger-row
    record_applied proxy).

    Returns:
    * ``None`` when ``record_provenance_kind == "INITIALIZATION_BASELINE"``
      after strictly verifying the baseline header fractal (all CMD
      timestamps/ids None, ``is_cmd_effective is None``,
      ``is_confirmed is True``, baseline triple non-blank).
    * ``(origin_date_iso, last_change_date_iso)`` when
      ``record_provenance_kind == "CMD"`` after verifying exact
      ``is_cmd_effective is True`` (UB-12 item 5), ``is_confirmed is
      True``, baseline triple None, and both applied timestamps usable
      aware datetimes with ``origin <= last_change == cmd_applied_at``.
    """
    if not isinstance(body, dict):
        raise Slice2Blocked(
            "RECORD_HEADER_PROVENANCE_INVALID",
            f"SS2.1:record {identity} is not a mapping")
    prov = body.get("record_provenance_kind")
    if prov == "INITIALIZATION_BASELINE":
        for cfield in ("origin_command_id", "origin_approval_ref",
                       "origin_cmd_applied_at", "last_change_command_id",
                       "last_change_approval_ref",
                       "last_change_cmd_applied_at", "cmd_applied_at"):
            if body.get(cfield) is not None:
                raise Slice2Blocked(
                    "RECORD_HEADER_FRACTAL_VIOLATION",
                    f"SS2.1:INITIALIZATION_BASELINE record {identity} "
                    f"must carry {cfield}=None")
        if body.get("is_cmd_effective") is not None:
            raise Slice2Blocked(
                "RECORD_HEADER_FRACTAL_VIOLATION",
                f"SS2.1:INITIALIZATION_BASELINE record {identity} "
                "must carry is_cmd_effective=None")
        if type(body.get("is_confirmed")) is not bool or \
                body.get("is_confirmed") is not True:
            raise Slice2Blocked(
                "RECORD_HEADER_FRACTAL_VIOLATION",
                f"SS2.1:INITIALIZATION_BASELINE record {identity} "
                "must carry is_confirmed=True")
        for bfield in ("baseline_source_ref", "baseline_source_digest",
                       "initialization_manifest_ref"):
            val = body.get(bfield)
            if type(val) is not str or not val.strip():
                raise Slice2Blocked(
                    "RECORD_HEADER_FRACTAL_VIOLATION",
                    f"SS2.1:INITIALIZATION_BASELINE record {identity} "
                    f"missing non-blank {bfield}")
        return None
    if prov == "CMD":
        if type(body.get("is_cmd_effective")) is not bool or \
                body.get("is_cmd_effective") is not True:
            raise Slice2Blocked(
                "RECORD_HEADER_IS_CMD_EFFECTIVE_INVALID",
                f"SS2.1/UB-12:CMD record {identity} must carry exact "
                f"bool is_cmd_effective=True, got "
                f"{body.get('is_cmd_effective')!r}")
        if type(body.get("is_confirmed")) is not bool or \
                body.get("is_confirmed") is not True:
            raise Slice2Blocked(
                "RECORD_HEADER_FRACTAL_VIOLATION",
                f"SS2.1:CMD record {identity} must carry exact bool "
                "is_confirmed=True")
        for bfield in ("baseline_source_ref", "baseline_source_digest",
                       "initialization_manifest_ref"):
            if body.get(bfield) is not None:
                raise Slice2Blocked(
                    "RECORD_HEADER_FRACTAL_VIOLATION",
                    f"SS2.1:CMD record {identity} must carry {bfield}=None")
        origin_raw = body.get("origin_cmd_applied_at")
        last_raw = body.get("last_change_cmd_applied_at")
        compat_raw = body.get("cmd_applied_at")
        origin_date, last_date = _require_applied_stamp_tuple(
            identity, (origin_raw, last_raw))
        origin_dt = _as_aware_dt(origin_raw)
        last_dt = _as_aware_dt(last_raw)
        compat_dt = _as_aware_dt(compat_raw)
        if origin_dt is None or last_dt is None or compat_dt is None or \
                origin_dt > last_dt or compat_dt != last_dt:
            raise Slice2Blocked(
                "RECORD_APPLIED_STAMP_MALFORMED",
                f"SS2.1:CMD record {identity} violates origin <= "
                "last_change == cmd_applied_at")
        return origin_date, last_date
    raise Slice2Blocked(
        "RECORD_HEADER_PROVENANCE_INVALID",
        f"SS2.1:record {identity} carries invalid or missing "
        f"record_provenance_kind={prov!r}")


def _section_applied_stamps(bodies):
    """Extract (origin_cmd_applied_at, last_change_cmd_applied_at)
    directly from the SS2.1 UnifiedFormalRecordHeader on each CMD
    record in ``bodies``; INITIALIZATION_BASELINE records carry no
    CMD applied stamps and are absent."""
    out = {}
    for body in bodies:
        identity = _record_applied_identity(
            body.get("record_kind"), body)
        if identity is None:
            continue
        parsed = _extract_header_stamps(body, identity=identity)
        if parsed is not None:
            out[identity] = (
                body["origin_cmd_applied_at"],
                body["last_change_cmd_applied_at"],
            )
    return out


def _section_records_changed_on(section, trade_date):
    """SS2.4 rule 3: a non-T-1 domain contains same-day CMD changes
    iff at least one CMD-provenance record IN THE ENVELOPE has its
    header origin_cmd_applied_at or last_change_cmd_applied_at UTC+8
    local date equal to ``trade_date`` (INITIALIZATION_BASELINE
    records carry no CMD timestamp and never trigger True)."""
    if not isinstance(section, dict):
        return False
    records = section.get("records")
    if records is not None:
        for body in records:
            if not isinstance(body, dict):
                continue
            if body.get("record_provenance_kind") != "CMD":
                continue
            origin = body.get("origin_cmd_applied_at")
            last = body.get("last_change_cmd_applied_at")
            if _local_date8(origin) == trade_date or \
                    _local_date8(last) == trade_date:
                return True
        return False
    stamps = section.get("record_applied_stamps") or {}
    return any(
        _local_date8(origin) == trade_date
        or _local_date8(last) == trade_date
        for origin, last in stamps.values())


def _t_minus_1_tenure_body(state, body, business_date):
    """The version of this tenure that was current at T-1
    (UB-12 second leg, round-13 residual fix batch 3,
    supplementary group 1): walk the reduction's
    tenure_versions in ledger order and take the last version
    whose own end write -- the revoked / ended applied stamp
    the version body itself carries -- precedes
    business_date; a version carrying no end stamp is a
    creation-state body.  Returns None when no pre-T version
    exists (the caller fails closed): once a tenure was
    changed on/after T, its current body is never its own
    T-1 version.

    Every candidate version is shape-validated IN PRESENCE
    before its stamps are read (round-13 residual fix batch
    6, Mira 7884096217 item 2): the batch-4 form read only
    the first non-None end stamp, so a well-formed revoked
    stamp masked a garbage / naive ended stamp, and a
    both-stamps-None version smuggled a garbage business
    end date into the section, where the caller's five-field
    reset erased it -- while the same bad body with valid_to
    present was refused by the in-presence validator.  The
    walk now runs _validate_tenure_end_shapes on each
    candidate first (both end stamps, both business end
    dates and valid_to), so the selection below only ever
    reads usable stamps; the old first-stamp malformed
    branch is subsumed by the validator's
    ROLE_TENURE_END_STAMP_MALFORMED refusal.  The
    double-None creation form stays legal (Mira ruling
    7884096217)."""
    chosen = None
    for version in state.get("tenure_versions") or []:
        if version.get("role_record_id") != \
                body.get("role_record_id"):
            continue
        _validate_tenure_end_shapes(version)
        stamp = version.get("revoked_cmd_applied_at")
        if stamp is None:
            stamp = version.get("ended_cmd_applied_at")
        if stamp is None:
            chosen = version
            continue
        if _local_date8(stamp) < business_date:
            chosen = version
    if chosen is body:
        return None
    return chosen


def _section_for_domain(state, domain, business_date,
                        prev_trade_date=None, as_of_date=None):
    """SS2.2.3 / SS2.2.4 snapshot section reduction (slice-2 fix
    round 13 item 2, S2-01; round-13 residual R4 calibres): per
    domain, the coverage object universe from the SS2.2.4 source,
    the coverage-decision records, the attached historical
    records (role domains only) and the same-day role changes
    (SAME_DAY only) -- four sets the frozen design keeps strictly
    apart.  R4: the PRIOR universe and tenure split read the T-1
    companion (registry cycles live on prev_trade_date, tenure
    activity reconstructed as of that date per SS2.9.5 / UB-12),
    SAME_DAY changes are selected by their ledger APPLIED date
    (SS2.9.5), the FADE universe spans every identity-ledger
    cycle, and a live mainline without a ScopeRecord is reported
    through unknown_reasons (coverage UNKNOWN), never legitimised
    as VERIFIED_ABSENT."""
    if domain == "REGISTRY_LIVE_IDENTITY":
        records = [state["registry"][k]
                   for k in sorted(state["registry"])]
        return {"records": records, "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": {},
                "section_date": business_date,
                "record_applied_stamps":
                    _section_applied_stamps(records),
                "universe_keys":
                    [(k,) for k in sorted(state["registry"])]}
    if domain == "LIVE_SCOPE":
        live = sorted(mid for mid, body in state["registry"].items()
                      if body["is_live"] is True)
        records = [state["scopes"][mid] for mid in live
                   if mid in state["scopes"]]
        unknown = {(mid,): "LIVE_SCOPE_RECORD_MISSING"
                   for mid in live if mid not in state["scopes"]}
        return {"records": records, "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": unknown,
                "section_date": business_date,
                "record_applied_stamps":
                    _section_applied_stamps(records),
                "universe_keys": [(mid,) for mid in live]}
    if domain == "FORMAL_FADE_CMD":
        versions = state.get("registry_versions")
        if versions is None:
            versions = list(state["registry"].values())
        universe = {(body["mainline_id"], body["identity_cycle_id"])
                    for body in versions}
        universe |= set(state["fades"]) | set(state["exits"])
        records = []
        for key in sorted(universe):
            if key in state["fades"]:
                records.append(state["fades"][key])
            if key in state["exits"]:
                records.append(state["exits"][key])
        return {"records": records, "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": {},
                "section_date": business_date,
                "record_applied_stamps":
                    _section_applied_stamps(records),
                "universe_keys": sorted(universe)}
    if domain == "FORMAL_ANNOTATION":
        live_cycles = sorted(
            {(mid, body["identity_cycle_id"])
             for mid, body in state["registry"].items()
             if body["is_live"] is True})
        live_set = set(live_cycles)
        records = [body for key, body in
                   sorted(state["annotations"].items())
                   if key in live_set]
        return {"records": records, "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": {},
                "section_date": business_date,
                "record_applied_stamps":
                    _section_applied_stamps(records),
                "universe_keys": live_cycles}
    if domain in _ROLE_DOMAINS:
        if domain == "PRIOR_ROLE_T_MINUS_1":
            if prev_trade_date is None:
                raise Slice2Blocked(
                    "PRIOR_COMPANION_DATE_UNAVAILABLE",
                    "SS2.2.4:the PRIOR_ROLE_T_MINUS_1 universe is "
                    "the T-1 companion live set; without the "
                    "previous trading day from the pinned M01 "
                    "calendar the section cannot be derived and "
                    "fails closed, never by natural-day arithmetic")
            versions = state.get("registry_versions")
            if versions is None:
                versions = list(state["registry"].values())
            # UB-12 / SS2.1: read provenance, is_cmd_effective and
            # both applied timestamps directly from each record's
            # UnifiedFormalRecordHeader (no proxy map).
            slots = set()
            for body in versions:
                if not _registry_live_on(body, prev_trade_date):
                    continue
                reg_stamps = _extract_header_stamps(
                    body,
                    identity=_record_applied_identity(
                        "REGISTRY_RECORD", body))
                if reg_stamps is not None:
                    origin_date, _registry_last_date = reg_stamps
                    if origin_date >= business_date:
                        continue
                slots |= {(body["mainline_id"],
                           body["identity_cycle_id"], role)
                          for role in _ROLE_DOMAIN_SLOTS}
            records, historical = [], []
            unknown_reasons = {}
            for body in state["tenures"].values():
                key = _record_object_key(body)
                if key not in slots or \
                        body["valid_from"] > prev_trade_date:
                    continue
                _validate_tenure_end_shapes(body)
                tenure_stamps = _extract_header_stamps(
                    body,
                    identity=("ROLE_TENURE", body["role_record_id"]))
                if tenure_stamps is None:
                    # UB-13: INITIALIZATION_BASELINE tenure carries
                    # origin_cmd_applied_at=None and
                    # is_cmd_effective=None; its T-1 slot is UNKNOWN
                    # with the frozen code BASELINE_CMD_TIME_UNAVAILABLE.
                    unknown_reasons[key] = \
                        "BASELINE_CMD_TIME_UNAVAILABLE"
                    continue
                origin_date, last_date = tenure_stamps
                if origin_date >= business_date:
                    # Created on/after T (e.g. a backdated
                    # appointment applied today): not a T-1
                    # object at all.
                    continue
                effective = body
                if last_date >= business_date:
                    # UB-12 second leg: the current body
                    # reflects a change applied on/after T and
                    # must never enter the T-1 section raw --
                    # carry the T-1 version body from the
                    # reduction's version list, or fail
                    # closed.  The historical classification
                    # below reads the same rolled-back body
                    # (historical obeys the same gate).
                    effective = _t_minus_1_tenure_body(
                        state, body, business_date)
                    if effective is None:
                        raise Slice2Blocked(
                            "PRIOR_TENURE_VERSION_UNAVAILABLE",
                            "UB-12:tenure "
                            f"{body['role_record_id']} was last "
                            f"changed on {last_date}, on/after "
                            f"T {business_date}, and the "
                            "reduction carries no pre-T version "
                            "of it; the T-1 section fails "
                            "closed, never with the current body")
                    if _record_object_key(effective) != key:
                        raise Slice2Blocked(
                            "PRIOR_TENURE_VERSION_KEY_MISMATCH",
                            "UB-12:the rolled-back T-1 version "
                            f"of tenure {body['role_record_id']} "
                            "is bound to object key "
                            f"{_record_object_key(effective)}, "
                            f"not the current body's key "
                            f"{key}; a version bound to another "
                            "object never reads as this tenure "
                            "being absent at T-1 (round-13 "
                            "residual fix batch 4, item 7; "
                            "the code is SELF-CHOSEN)")
                    if effective["valid_from"] > \
                            prev_trade_date:
                        continue
                if effective["valid_to"] is not None and \
                        _tenure_ended_by(effective,
                                         prev_trade_date,
                                         prior=True):
                    historical.append(effective)
                else:
                    # The T-1 point-in-time body: at T-1 the
                    # segment was still open, so the envelope
                    # carries it with EVERY end field reset --
                    # valid_to, both business end dates and
                    # both applied end stamps (round-13
                    # residual fix batch 3, item 3: the
                    # business end dates are part of the
                    # reset; the batch-2 form left
                    # revoked_or_replaced_trade_date /
                    # ended_trade_date in place, so the T-1
                    # body disagreed with the M11 active
                    # shape, whose end dates are None).
                    records.append({
                        **effective, "valid_to": None,
                        "revoked_or_replaced_trade_date": None,
                        "revoked_cmd_applied_at": None,
                        "ended_trade_date": None,
                        "ended_cmd_applied_at": None})
            if unknown_reasons:
                # Round-13 residual fix batch 4, item 7:
                # coverage is per SLOT -- a slot carrying an
                # UNKNOWN reason never also carries VERIFIED
                # bodies (SS2.2.3 row C4: an UNKNOWN slot
                # holds no records); a stamped sibling tenure
                # never legitimises the slot that a stamp-less
                # tenure made UNKNOWN.
                records = [b for b in records
                           if _record_object_key(b)
                           not in unknown_reasons]
                historical = [b for b in historical
                              if _record_object_key(b)
                              not in unknown_reasons]
            records.sort(key=lambda b: (_record_object_key(b),
                                        b["role_record_id"]))
            historical.sort(key=lambda b: (_record_object_key(b),
                                           b["role_record_id"]))
            return {"records": records,
                    "historical_records": historical,
                    "same_day_role_changes": [],
                    "unknown_reasons": unknown_reasons,
                    "section_date": prev_trade_date,
                    "universe_keys": sorted(slots)}
        slots = {(body["mainline_id"], body["identity_cycle_id"],
                  role)
                 for body in state["registry"].values()
                 if body["is_live"] is True
                 for role in _ROLE_DOMAIN_SLOTS}
        # SS2.9.5 / SS2.1: same-day CMD_ROLE_CHANGE events are
        # selected strictly by their own UnifiedFormalRecordHeader
        # last_change_cmd_applied_at (== cmd_applied_at) UTC+8 local
        # date against anchor (no retired ledger-row proxy map).
        anchor = as_of_date or business_date
        changes = []
        for body in state["change_events"]:
            stamp = body.get("last_change_cmd_applied_at")
            if stamp is None:
                raise Slice2Blocked(
                    "SAME_DAY_CHANGE_APPLIED_STAMP_MISSING",
                    "SS2.9.5:role change event "
                    f"{body['role_change_event_id']} carries no "
                    "record-header last_change_cmd_applied_at; "
                    "same-day selection is by applied date only and "
                    "fails closed, never by a business-date "
                    "comparison")
            stamp_date = _local_date8(stamp)
            if stamp_date is None:
                raise Slice2Blocked(
                    "SAME_DAY_CHANGE_APPLIED_STAMP_MALFORMED",
                    "SS2.9.5:role change event "
                    f"{body['role_change_event_id']} carries "
                    f"last_change_cmd_applied_at {stamp!r}, "
                    "which is not a usable aware timestamp; "
                    "same-day selection fails closed on a "
                    "malformed stamp, never by silently "
                    "excluding the event")
            if stamp_date == anchor:
                changes.append(body)
        changes.sort(key=lambda b: b["role_change_event_id"])
        slots |= {_record_object_key(b) for b in changes}
        records, historical = [], []
        unknown_reasons = {}
        for body in state["tenures"].values():
            key = _record_object_key(body)
            if key not in slots:
                continue
            _validate_tenure_end_shapes(body)
            tenure_stamps = _extract_header_stamps(
                body,
                identity=("ROLE_TENURE", body["role_record_id"]))
            if tenure_stamps is None:
                # UB-13: INITIALIZATION_BASELINE tenure carries
                # origin_cmd_applied_at=None and is_cmd_effective=None;
                # its slot is UNKNOWN with BASELINE_CMD_TIME_UNAVAILABLE
                # (consistent with PRIOR_ROLE_T_MINUS_1 and
                # _initialization_section).
                unknown_reasons[key] = "BASELINE_CMD_TIME_UNAVAILABLE"
                continue
            if body["valid_to"] is None:
                records.append(body)
            elif _tenure_ended_by(body, anchor, prior=False):
                historical.append(body)
            else:
                raise Slice2Blocked(
                    "ROLE_TENURE_END_NOT_YET_EFFECTIVE",
                    "SS2.2.3:tenure "
                    f"{body['role_record_id']} carries valid_to "
                    f"{body['valid_to']} whose end has not taken "
                    f"effect at {anchor}; it is neither an "
                    "active tenure nor an ended historical tenure "
                    "and the reduction fails closed")
        if unknown_reasons:
            records = [b for b in records
                       if _record_object_key(b) not in unknown_reasons]
            historical = [b for b in historical
                          if _record_object_key(b) not in unknown_reasons]
        records.sort(key=lambda b: (_record_object_key(b),
                                    b["role_record_id"]))
        historical.sort(key=lambda b: (_record_object_key(b),
                                       b["role_record_id"]))
        return {"records": records, "historical_records": historical,
                "same_day_role_changes": changes,
                "unknown_reasons": unknown_reasons,
                "section_date": anchor,
                "section_valid_date": anchor,
                "universe_keys": sorted(slots)}
    if domain == "ACTIVE_POOL_T_MINUS_1":
        universe = sorted({_record_object_key(b)
                           for b in state["pool_segments"].values()})
        records = [b for sid, b in state["pool_segments"].items()
                   if sid not in state["pool_exits"]]
        records.sort(key=_record_object_key)
        return {"records": records, "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": {},
                "section_date": business_date,
                "universe_keys": universe}
    raise CmdContractError(
        f"no slice-2 snapshot record reduction for domain {domain}")


_COVERAGE_ITEM_FIELDS = (
    "object_key", "coverage_state", "source_snapshot_ref",
    "source_digest", "evidence_refs", "reason_code", "observed_at")
_COVERAGE_ENUMERATION_FIELDS = (
    "enumeration_status", "enumeration_source_ref",
    "enumeration_source_digest", "enumerated_object_keys",
    "enumeration_is_empty")
_SNAPSHOT_COVERAGE_FIELDS = (
    "coverage_enumeration", "coverage_items", "coverage_status",
    "is_verified_legal_empty")
# Round-13 residual fix batch 4 (7882515475 item 3): a coverage
# reason_code is a code-shaped identifier -- upper-case snake
# form.  Implicit tokens ("latest"), placeholders ("code") and
# garbage ("!!!") are not codes; the frozen codes and the
# sections' own codes all carry this shape.
_REASON_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_COVERAGE_RECORD_ID_FIELDS = (
    "fade_event_id", "live_exit_event_id", "role_record_id",
    "qualification_segment_id", "annotation_id", "record_id",
    "domain_event_id")


def _canonical_key_order(key):
    return canonical_encode(tuple(key))


def _build_snapshot_coverage(domain, *, universe_keys, records,
                             historical_records, snapshot_version,
                             ledger_as_of_iso, enumeration_verified,
                             enumeration_source_ref,
                             unknown_reasons=None):
    """SS2.2.1 / SS2.2.2 / SS2.2.3 coverage construction (S2-01):
    one CoverageItem per enumerated object key of the SS2.2.4
    universe -- a fade confirmation and its exit share ONE item,
    objects with no coverage-decision record are VERIFIED_ABSENT
    and are enumerated, never silently dropped, and the
    enumeration is never reverse-derived from the records that
    happen to be present (the universe is the caller's input,
    computed from the domain reduction).  Returns (enumeration,
    items, coverage_status, is_verified_legal_empty) with the
    SS2.2.3 derivation equations applied."""
    keys = sorted({tuple(k) for k in universe_keys},
                  key=_canonical_key_order)
    if enumeration_verified:
        enumeration = {
            "enumeration_status": "VERIFIED",
            "enumeration_source_ref": enumeration_source_ref,
            "enumeration_source_digest": sha256_hex(
                canonical_encode(tuple(keys))),
            "enumerated_object_keys": [
                {"domain": domain, "components": list(k)}
                for k in keys],
            "enumeration_is_empty": len(keys) == 0,
        }
    else:
        # Round-13 residual R1: an UNKNOWN enumeration still
        # enumerates the checked subset -- the full SS2.2.4
        # universe handed in by the caller -- so ABSENT objects
        # stay visible and the item keys correspond exactly; it
        # carries no source reference or digest (SS2.2.2), and
        # its VERIFIED status is never reverse-derived from the
        # records that happen to be present.
        enumeration = {
            "enumeration_status": "UNKNOWN",
            "enumeration_source_ref": None,
            "enumeration_source_digest": None,
            "enumerated_object_keys": [
                {"domain": domain, "components": list(k)}
                for k in keys],
            "enumeration_is_empty": len(keys) == 0,
        }
    present = {}
    for body in records:
        present.setdefault(_record_object_key(body), []).append(body)
    hist_keys = {_record_object_key(b) for b in historical_records}
    reasons = {tuple(k): v
               for k, v in (unknown_reasons or {}).items()}
    items = []
    if True:
        for key in keys:
            bodies = present.get(key)
            if not bodies and key not in hist_keys \
                    and key in reasons:
                items.append({
                    "object_key": {"domain": domain,
                                   "components": list(key)},
                    "coverage_state": "UNKNOWN",
                    "source_snapshot_ref": None,
                    "source_digest": None,
                    "evidence_refs": [],
                    "reason_code": reasons[key],
                    "observed_at": None,
                })
            elif bodies:
                evidence = {snapshot_version}
                for body in bodies:
                    for field in _COVERAGE_RECORD_ID_FIELDS:
                        value = body.get(field)
                        if type(value) is str and value:
                            evidence.add(value)
                            break
                items.append({
                    "object_key": {"domain": domain,
                                   "components": list(key)},
                    "coverage_state": "VERIFIED_PRESENT",
                    "source_snapshot_ref": snapshot_version,
                    "source_digest": sha256_hex(canonical_encode(
                        _tuplify(bodies))),
                    "evidence_refs": sorted(evidence),
                    "reason_code": None,
                    "observed_at": ledger_as_of_iso,
                })
            else:
                # Round-13 fix batch 8 (7886550728 item 1,
                # evidence leg): an ABSENT item may cite the
                # attested enumeration ref ONLY when the
                # enumeration itself is verified for THIS
                # envelope; after a downgrade (enumeration
                # UNKNOWN -- e.g. the combined-proof touched
                # set cannot explain the growth) the attested
                # ref does not cover the key and must not be
                # cited; the item cites this section's own
                # snapshot version instead.
                items.append({
                    "object_key": {"domain": domain,
                                   "components": list(key)},
                    "coverage_state": "VERIFIED_ABSENT",
                    "source_snapshot_ref": snapshot_version,
                    "source_digest": sha256_hex(canonical_encode(
                        (domain, key, "VERIFIED_ABSENT",
                         ledger_as_of_iso))),
                    "evidence_refs": [
                        enumeration_source_ref
                        if enumeration_verified and
                        enumeration_source_ref is not None
                        else snapshot_version],
                    "reason_code": None,
                    "observed_at": ledger_as_of_iso,
                })
    coverage_status = "VERIFIED" if (
        enumeration_verified
        and all(i["coverage_state"] in
                ("VERIFIED_PRESENT", "VERIFIED_ABSENT")
                for i in items)) else "UNKNOWN"
    if coverage_status != "VERIFIED":
        is_verified_legal_empty = None
    elif records:
        is_verified_legal_empty = False
    else:
        is_verified_legal_empty = True
    return (enumeration, items, coverage_status,
            is_verified_legal_empty)


def _validate_snapshot_coverage(domain, *, enumeration, items,
                                records, historical_records,
                                same_day_role_changes,
                                coverage_status,
                                is_verified_legal_empty,
                                diagnostics=None, cutoff_at=None,
                                section_date=None,
                                section_valid_date=None,
                                trade_date=None):
    """SS2.2.3 write-side structural validation (S2-01), with the
    G09/G10 guard discipline: any structural violation raises
    before the envelope is persisted, so the whole transaction
    rolls back -- a malformed envelope is never written and
    never defaulted.  Round-13 residual R3: the refusal is a
    Slice2Blocked, so on the command path the audited BLOCKED
    terminal state is written (SS5.3) instead of the failure
    escaping as a bare exception; the checks are the frozen
    SS2.2.1 / SS2.2.2 closed sets and formats, with no implicit
    reference, no non-hex digest, no unparseable observed_at,
    evidence strictly ascending and unique, UNKNOWN items and
    enumerations carrying no fabricated source, and item keys
    corresponding exactly to the enumerated keys in BOTH
    enumeration states."""
    def refuse(message):
        raise Slice2Blocked(
            "SNAPSHOT_COVERAGE_VALIDATION_FAILED",
            f"SS2.2.3 coverage validation: {message}")

    if not isinstance(enumeration, dict):
        refuse("coverage_enumeration is not a record")
    # Round-13 residual fix batch 3 (7881341400 item 2 +
    # supplementary group 4): the validator's own containers
    # and anchors are shape-checked before any iteration or
    # comparison -- a non-list container, an unknown domain
    # or a malformed section date is a contract refusal,
    # never a bare TypeError / KeyError or a lexicographic
    # comparison downstream.
    if type(domain) is not str or \
            domain not in _OBJECT_KEY_COMPONENT_COUNTS:
        refuse(f"snapshot domain {domain!r} is outside the "
               "closed SS2.2.0 domain set")
    for _name, _container in (
            ("items", items), ("records", records),
            ("historical_records", historical_records),
            ("same_day_role_changes", same_day_role_changes)):
        if not isinstance(_container, (list, tuple)):
            refuse(f"coverage {_name} is not a list of records")
    if diagnostics is not None and \
            not isinstance(diagnostics, (list, tuple)):
        refuse("coverage diagnostics is not a list of records")
    for _name, _anchor in (("section_date", section_date),
                           ("section_valid_date",
                            section_valid_date)):
        if _anchor is not None and \
                _iso_date_or_none(_anchor) is None:
            refuse(f"the coverage {_name} {_anchor!r} is not "
                   "a strict ISO date")
    for field in _COVERAGE_ENUMERATION_FIELDS:
        if field not in enumeration:
            refuse(f"coverage_enumeration missing field {field}")
    extra = sorted(set(enumeration)
                   - set(_COVERAGE_ENUMERATION_FIELDS),
                   key=repr)
    if extra:
        refuse("coverage_enumeration carries fields outside the "
               f"frozen SS2.2.2 closed set: {extra}")
    cutoff_moment = None
    if cutoff_at is not None:
        cutoff_moment = _parse_aware_iso(cutoff_at)
        if cutoff_moment is None:
            refuse("the coverage cutoff_at is not an aware ISO "
                   "timestamp")
    enum_status = enumeration["enumeration_status"]
    if enum_status not in ("VERIFIED", "UNKNOWN"):
        refuse(f"enumeration_status {enum_status!r} outside the "
               "closed set")
    if not isinstance(enumeration["enumerated_object_keys"],
                      (list, tuple)):
        refuse("coverage_enumeration.enumerated_object_keys "
               "is not a list")
    enum_keys = []
    for entry in enumeration["enumerated_object_keys"]:
        shape_error = _object_key_shape_error(entry, domain)
        if shape_error is not None:
            refuse(shape_error)
        enum_keys.append(tuple(entry["components"]))
    if enum_keys != sorted(set(enum_keys),
                           key=_canonical_key_order):
        refuse("enumerated_object_keys are not strictly ascending "
               "and unique in canonical byte order")
    if type(enumeration["enumeration_is_empty"]) is not bool:
        refuse("enumeration_is_empty must be an exact boolean, "
               "not a truthy/falsy stand-in (SS2.2.2)")
    if enumeration["enumeration_is_empty"] != (len(enum_keys) == 0):
        refuse("enumeration_is_empty contradicts "
               "enumerated_object_keys")
    if enum_status == "VERIFIED":
        if type(enumeration["enumeration_source_ref"]) is not str \
                or not enumeration[
                    "enumeration_source_ref"].strip():
            refuse("a VERIFIED enumeration without a fixed source "
                   "ref")
        if enumeration["enumeration_source_ref"] != \
                enumeration["enumeration_source_ref"].strip():
            refuse("a VERIFIED enumeration source ref is "
                   "whitespace-padded; a fixed reference "
                   "carries no padding (SS2.2.2)")
        if _is_implicit_ref(enumeration["enumeration_source_ref"]):
            refuse("a VERIFIED enumeration source ref must be a "
                   "fixed version reference; implicit tokens such "
                   "as 'latest' are forbidden (SS2.2.2)")
        digest = enumeration["enumeration_source_digest"]
        if type(digest) is not str or not _SHA256_HEX_RE.match(digest):
            refuse("a VERIFIED enumeration without a 64-character "
                   "lowercase hex source digest (SS2.2.2)")
    elif enumeration["enumeration_source_ref"] is not None or \
            enumeration["enumeration_source_digest"] is not None:
        refuse("an UNKNOWN enumeration carrying a source ref or "
               "digest (SS2.2.2)")
    item_keys = []
    states = {}
    for item in items:
        if not isinstance(item, dict):
            refuse("a coverage item is not a record")
        for field in _COVERAGE_ITEM_FIELDS:
            if field not in item:
                refuse(f"a coverage item is missing field {field}")
        extra = sorted(set(item) - set(_COVERAGE_ITEM_FIELDS),
                       key=repr)
        if extra:
            refuse("a coverage item carries fields outside the "
                   f"frozen SS2.2.1 closed set: {extra}")
        okey = item["object_key"]
        shape_error = _object_key_shape_error(okey, domain)
        if shape_error is not None:
            refuse(shape_error)
        key = tuple(okey["components"])
        item_keys.append(key)
        state = item["coverage_state"]
        if state not in ("VERIFIED_PRESENT", "VERIFIED_ABSENT",
                         "UNKNOWN"):
            refuse(f"coverage_state {state!r} outside the closed "
                   "set")
        states[key] = state
        if state in ("VERIFIED_PRESENT", "VERIFIED_ABSENT"):
            if type(item["source_snapshot_ref"]) is not str or \
                    not item["source_snapshot_ref"].strip():
                refuse("a VERIFIED coverage item without a fixed "
                       "source_snapshot_ref")
            if item["source_snapshot_ref"] != \
                    item["source_snapshot_ref"].strip():
                refuse("a VERIFIED coverage item source ref is "
                       "whitespace-padded; a fixed reference "
                       "carries no padding (SS2.2.1)")
            if _is_implicit_ref(item["source_snapshot_ref"]):
                refuse("a VERIFIED coverage item source ref must "
                       "be a fixed version reference; implicit "
                       "tokens such as 'latest' are forbidden "
                       "(SS2.2.1)")
            digest = item["source_digest"]
            if type(digest) is not str or \
                    not _SHA256_HEX_RE.match(digest):
                refuse("a VERIFIED coverage item without a "
                       "64-character lowercase hex source digest "
                       "(SS2.2.1)")
            evidence = item["evidence_refs"]
            if not isinstance(evidence, (list, tuple)) or \
                    not evidence or any(
                        type(e) is not str or not e.strip()
                        or e != e.strip()
                        or _is_implicit_ref(e)
                        for e in evidence):
                refuse("a VERIFIED coverage item without "
                       "evidence refs: every entry must be a "
                       "fixed, whitespace-unpadded, non-implicit "
                       "reference (SS2.2.1)")
            if list(evidence) != sorted(set(evidence)):
                refuse("a VERIFIED coverage item evidence_refs "
                       "must be strictly ascending and unique "
                       "(SS2.2.1)")
            if item["reason_code"] is not None:
                refuse("a VERIFIED coverage item carrying a "
                       "reason_code")
            observed = _parse_aware_iso(item["observed_at"])
            if observed is None:
                refuse("a VERIFIED coverage item observed_at is "
                       "not an aware ISO timestamp (SS2.2.1)")
            if cutoff_moment is not None and observed > cutoff_moment:
                refuse("a VERIFIED coverage item observed_at is "
                       "after the envelope cutoff_at (SS2.2.1)")
        else:
            if item["source_snapshot_ref"] is not None or \
                    item["source_digest"] is not None or \
                    not isinstance(item["evidence_refs"],
                                   (list, tuple)) or \
                    len(item["evidence_refs"]) != 0:
                refuse("an UNKNOWN coverage item carrying a "
                       "source snapshot ref, digest or evidence "
                       "(SS2.2.1)")
            if type(item["reason_code"]) is not str or \
                    not item["reason_code"].strip() or \
                    item["reason_code"] != \
                    item["reason_code"].strip():
                refuse("an UNKNOWN coverage item without a "
                       "reason_code (a whitespace-padded code "
                       "is not a code)")
            if not _REASON_CODE_RE.match(item["reason_code"]):
                refuse("an UNKNOWN coverage item reason_code "
                       f"{item['reason_code']!r} is not a "
                       "code-shaped identifier: implicit "
                       "tokens, placeholders and garbage "
                       "strings are not reason codes (SS2.2.1)")
            if item["observed_at"] is not None:
                observed = _parse_aware_iso(item["observed_at"])
                if observed is None:
                    refuse("an UNKNOWN coverage item observed_at "
                           "is not an aware ISO timestamp "
                           "(SS2.2.1)")
                if cutoff_moment is not None and \
                        observed > cutoff_moment:
                    refuse("an UNKNOWN coverage item observed_at "
                           "is after the envelope cutoff_at "
                           "(SS2.2.1)")
    if len(set(item_keys)) != len(item_keys):
        refuse("duplicate coverage item object keys")
    if item_keys != sorted(item_keys, key=_canonical_key_order):
        refuse("coverage items are not in canonical key order")
    if set(item_keys) != set(enum_keys):
        refuse("coverage item keys do not correspond exactly to "
               "the enumerated object keys")
    diag_codes = None
    if diagnostics is not None:
        # Round-13 residual fix batch 4 (7882421478 item 4 +
        # 7882515475 item 2): every diagnostics entry must be
        # a record carrying a string code -- a number, None, a
        # bare string, a missing code, a None code or an
        # unhashable code is a contract refusal, never
        # silently filtered out of the code set and never a
        # bare TypeError from the set comprehension.
        diag_codes = set()
        for _diag in diagnostics:
            if not isinstance(_diag, dict) or \
                    type(_diag.get("code")) is not str:
                refuse("coverage diagnostics carry an entry "
                       "that is not a record with a string "
                       "code (SS2.2.1)")
            diag_codes.add(_diag["code"])
    for item in items:
        code = item.get("reason_code")
        if code is None:
            continue
        if type(code) is not str or diag_codes is None or \
                code not in diag_codes:
            refuse(f"coverage item reason_code {code!r} has no "
                   "corresponding Diagnostic in the envelope "
                   "(SS2.2.1)")
    derived_status = "VERIFIED" if (
        enum_status == "VERIFIED"
        and all(s in ("VERIFIED_PRESENT", "VERIFIED_ABSENT")
                for s in states.values())) else "UNKNOWN"
    if coverage_status != derived_status:
        refuse("coverage_status contradicts its SS2.2.3 "
               "derivation")
    def record_key(body, what):
        if not isinstance(body, dict) or \
                "record_kind" not in body:
            refuse(f"{what} carry a body that is not a record")
        try:
            key = _record_object_key(body)
            hash(key)
            return key
        except (KeyError, TypeError):
            refuse(f"{what} carry a body whose object key "
                   "fields are missing or malformed")

    # SS2.1 / SS2.1.1 / SS2.3.4 closed key sets + 14-field
    # UnifiedFormalRecordHeader + SS2.2.3 C8 + RH-REG-02 Option B
    # (Tony 2026-12-25): every body the write side is about to
    # persist -- current records, historical records and same-day
    # role changes alike -- must carry EXACTLY its closed business
    # key set PLUS the 14-field UnifiedFormalRecordHeader PLUS
    # record_kind, and pass full fractal header, record_source and
    # G10 temporal-chain validation (including INITIALIZATION_BASELINE
    # valid_from <= local_date_utc8(ledger_as_of) across all domains
    # carrying valid_from) before persistence.
    if type(trade_date) is date:
        _trade_date_obj = trade_date
    elif trade_date is not None:
        _trade_date_iso = _iso_date_or_none(trade_date)
        _trade_date_obj = (
            date.fromisoformat(_trade_date_iso)
            if _trade_date_iso is not None else None
        )
    else:
        _trade_date_obj = None
    for _body in list(records) + list(historical_records) + \
            list(same_day_role_changes):
        if not isinstance(_body, dict):
            continue
        _kind = _body.get("record_kind")
        _closed = _SECTION_RECORD_BODY_KEYS.get(_kind)
        if _closed is None:
            refuse(
                f"a snapshot body of kind {_kind!r} has no "
                "registered SS2.3.4 closed key set; the write "
                "side fails closed (C8)")
        _expected_full = _closed | RECORD_HEADER_FIELD_SET | {"record_kind"}
        if set(_body) != _expected_full:
            refuse(
                f"a snapshot {_kind} body key set "
                f"{sorted(_body, key=repr)} does not equal the "
                f"SS2.1/SS2.3.4 closed set "
                f"{sorted(_expected_full)}; missing="
                f"{sorted(_expected_full - set(_body))} extra="
                f"{sorted(set(_body) - _expected_full, key=repr)} "
                "(SS2.2.3 C8)")
        try:
            _hdr = extract_record_header(
                _body, object_kind=_kind, domain=domain)
            if cutoff_moment is not None:
                _valid_from_obj = None
                if "valid_from" in _body and _body["valid_from"] is not None:
                    _raw_vf = _body["valid_from"]
                    if type(_raw_vf) is date:
                        _valid_from_obj = _raw_vf
                    else:
                        _vf_iso = _iso_date_or_none(_raw_vf)
                        if _vf_iso is None:
                            refuse(
                                f"{_kind} valid_from {_raw_vf!r} is not "
                                "a strict ISO date (SS9.11 G10)")
                        _valid_from_obj = date.fromisoformat(_vf_iso)
                _hdr.validate_temporal_chain(
                    ledger_as_of=cutoff_moment,
                    cutoff_at=cutoff_moment,
                    domain=domain,
                    trade_date=_trade_date_obj,
                    valid_from=_valid_from_obj,
                )
        except CmdContractError as _exc:
            refuse(f"{_kind} UnifiedFormalRecordHeader violation: {_exc}")

    by_key = {}
    for body in records:
        by_key.setdefault(record_key(body, "records"),
                          []).append(body)
    hist_by_key = {}
    for body in historical_records:
        hist_by_key.setdefault(
            record_key(body, "historical_records"),
            []).append(body)
    if domain not in _ROLE_DOMAINS and historical_records:
        refuse("historical_records outside the two role domains")
    for body in historical_records:
        if not isinstance(body, dict) or \
                "record_kind" not in body or \
                "valid_to" not in body:
            refuse("historical_records carry a body that is "
                   "not a record with the tenure end fields")
        if body["record_kind"] != "ROLE_TENURE" or \
                body["valid_to"] is None:
            refuse("historical_records carry a record that is not "
                   "an ended FormalRoleTenure")
        # Round-13 residual fix batch 4 (7882515475 item 4):
        # the two business end dates of a historical body
        # round-trip as strict ISO dates, exactly like its
        # valid_to and its end stamps.
        _validate_tenure_end_shapes(body)
    if historical_records and domain in _ROLE_DOMAINS:
        # Round-13 residual fix batch 3 (supplementary groups
        # 2 + 4): historical tenures must actually have ENDED
        # at the section date under the conjunctive test, with
        # BOTH legs anchored on section_date -- the corrected
        # ruling abolishes section_valid_date as a second
        # anchor (it is shape-validated at the entry and
        # otherwise carries no anchor weight), and a
        # historical set without any guard date refuses
        # instead of skipping the guard: an old applied stamp
        # alone never files a tenure whose business valid_to
        # is still in the future as history.  The date comes
        # from the producing section; direct callers without
        # one fall back to the cutoff's local date.
        guard_date = section_date
        if guard_date is None and cutoff_at is not None:
            guard_date = _local_date8(cutoff_at)
        if guard_date is None:
            refuse("historical_records cannot be verified "
                   "without a section date (SS2.2.3)")
        for body in historical_records:
            if not _tenure_ended_by_at(
                    body, stamp_date_iso=guard_date,
                    valid_date_iso=guard_date,
                    prior=domain == "PRIOR_ROLE_T_MINUS_1"):
                refuse(
                    "historical_records carry tenure "
                    f"{body.get('role_record_id')} whose end "
                    f"has not taken effect at the section "
                    f"date {guard_date} (SS2.2.3)")
    if domain != "SAME_DAY_ROLE_AS_OF_T" and same_day_role_changes:
        refuse("same_day_role_changes outside "
               "SAME_DAY_ROLE_AS_OF_T")
    for body in same_day_role_changes:
        if not isinstance(body, dict) or \
                "record_kind" not in body:
            refuse("same_day_role_changes carry a body that "
                   "is not a record")
        if body["record_kind"] != "ROLE_CHANGE_EVENT":
            refuse("same_day_role_changes carry a record that is "
                   "not a CMD_ROLE_CHANGE event")
    for key, state in states.items():
        bodies = by_key.get(key, [])
        if state == "VERIFIED_ABSENT":
            if bodies:
                refuse(f"VERIFIED_ABSENT object {key} carries "
                       "coverage-decision records")
        elif state == "UNKNOWN":
            if bodies or hist_by_key.get(key):
                refuse(f"UNKNOWN object {key} carries records")
        else:
            if not bodies:
                refuse(f"VERIFIED_PRESENT object {key} carries no "
                       "record")
            kinds = [b["record_kind"] for b in bodies]
            if domain == "REGISTRY_LIVE_IDENTITY":
                if kinds != ["REGISTRY_RECORD"]:
                    refuse(f"REGISTRY object {key} must carry "
                           "exactly one RegistryRecord")
            elif domain == "LIVE_SCOPE":
                if kinds != ["SCOPE_RECORD"]:
                    refuse(f"LIVE_SCOPE object {key} must carry "
                           "exactly one ScopeRecord")
            elif domain == "FORMAL_ANNOTATION":
                if kinds != ["MAINLINE_ANNOTATION"]:
                    refuse(f"FORMAL_ANNOTATION object {key} must "
                           "carry exactly one annotation")
            elif domain == "ACTIVE_POOL_T_MINUS_1":
                if kinds != ["POOL_QUALIFICATION_RECORD"]:
                    refuse(f"pool object {key} must carry exactly "
                           "one active qualification record")
            elif domain == "FORMAL_FADE_CMD":
                fades = [b for b in bodies
                         if b["record_kind"] ==
                         "FADE_CONFIRMATION_EVENT"]
                exits = [b for b in bodies
                         if b["record_kind"] == "LIVE_EXIT_EVENT"]
                if len(fades) + len(exits) != len(bodies) or \
                        len(fades) > 1 or len(exits) > 1:
                    refuse(f"FORMAL_FADE_CMD object {key} carries "
                           "records outside the closed combinations")
                if exits and not fades and \
                        exits[0].get("exit_basis_kind") != \
                        "OWNER_APPROVED_NON_FADE":
                    refuse(f"FORMAL_FADE_CMD object {key}: a "
                           "CONFIRMED_FORMAL_FADE exit may not "
                           "stand alone")
                if exits and fades and \
                        exits[0].get("exit_basis_kind") != \
                        "CONFIRMED_FORMAL_FADE":
                    refuse(f"FORMAL_FADE_CMD object {key}: a fade "
                           "confirmation plus exit must be the "
                           "CONFIRMED_FORMAL_FADE combination")
            elif domain in _ROLE_DOMAINS:
                if any(k != "ROLE_TENURE" for k in kinds):
                    refuse(f"role object {key} carries a "
                           "non-tenure record")
                for b in bodies:
                    # Round-13 residual fix batch 4
                    # (7882421478 items 4 + 6, observation
                    # O4): a role body without valid_to
                    # refuses here instead of dying as a bare
                    # KeyError in the any() below; its end
                    # shapes are validated in presence and
                    # its valid_from must be a strict ISO
                    # date, never a lexicographic stand-in.
                    if "valid_to" not in b:
                        refuse(f"role object {key} carries a "
                               "tenure body without valid_to")
                    _validate_tenure_end_shapes(b)
                    if _iso_date_or_none(
                            b.get("valid_from")) is None:
                        refuse(f"role object {key} carries a "
                               "tenure body whose valid_from "
                               "is not a strict ISO date")
                if any(b["valid_to"] is not None for b in bodies):
                    refuse(f"role object {key}: an ended tenure "
                           "sits in records, not "
                           "historical_records")
                if key[2] == "FORMAL_LEADER" and len(bodies) != 1:
                    refuse(f"FORMAL_LEADER slot {key} must carry "
                           "exactly one active tenure")
    for key in by_key:
        if states.get(key) != "VERIFIED_PRESENT":
            refuse(f"records carry the uncovered object {key}")
    for key in hist_by_key:
        if key not in states:
            refuse(f"historical_records carry the uncovered "
                   f"object {key}")
    if coverage_status != "VERIFIED":
        if is_verified_legal_empty is not None:
            refuse("is_verified_legal_empty must be None when "
                   "coverage is UNKNOWN")
    elif records:
        if is_verified_legal_empty is not False:
            refuse("is_verified_legal_empty must be False when "
                   "records are non-empty under VERIFIED coverage")
    elif is_verified_legal_empty is not True:
        refuse("is_verified_legal_empty must be True for the "
               "verified legal-empty combinations")
    return True


def _initialization_section(domain, records, *,
                            registry_records=(),
                            shared_role_records=(),
                            prev_trade_date=None,
                            business_date=None):
    """Section shape for INITIALIZATION production (S2-01): the
    baseline record list of a domain may carry several cycle
    bodies of one object (the fix-round-3 ml-z trap: a Live
    cycle-2 body and an exited cycle-1 body of the same
    mainline), while the SS2.2.3 envelope records carry exactly
    the selected current body per object key -- the remaining
    cycle bodies stay in the baseline payload and the ledger,
    they never enter the snapshot.  Role baselines never
    enter either list: every baseline tenure is a UB-13
    object, its slot UNKNOWN (round-13 residual fix batch 4).

    Round-13 residual R4: the coverage UNIVERSE is the SS2.2.4
    source set, not the selected records' key set -- REGISTRY
    spans every baseline mainline, FADE spans every identity
    cycle in the registry baseline (eventless historical cycles
    included), LIVE_SCOPE spans the registry baseline's live
    mainlines (a live mainline without a ScopeRecord is an
    UNKNOWN item via unknown_reasons, never a legitimised
    ABSENT), ANNOTATION spans the live cycles, and the PRIOR
    section is derived from the shared role baseline under the
    T-1 rules of SS2.9.5 / UB-12.  SAME_DAY historical tenures
    must actually have ended by the section date."""
    if domain == "REGISTRY_LIVE_IDENTITY":
        by_mainline = {}
        for body in records:
            by_mainline.setdefault(body["mainline_id"],
                                   []).append(body)
        selected = []
        for mainline_id in sorted(by_mainline):
            bodies = by_mainline[mainline_id]
            chosen = bodies[0] if len(bodies) == 1 else \
                _select_current_registry_record(
                    bodies, mainline_id=mainline_id)
            if chosen is not None:
                selected.append(chosen)
        return {"records": selected, "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": {},
                "section_date": business_date,
                "universe_keys":
                    [(mid,) for mid in sorted(by_mainline)]}
    if domain == "LIVE_SCOPE":
        by_mainline = {}
        for body in records:
            by_mainline.setdefault(body["mainline_id"],
                                   []).append(body)
        selected = []
        for mainline_id in sorted(by_mainline):
            bodies = by_mainline[mainline_id]
            if len(bodies) == 1:
                selected.append(bodies[0])
                continue
            current = [b for b in bodies
                       if b.get("valid_to") is None]
            if len(current) != 1:
                raise CmdContractError(
                    "SS2.2.3: initialization LIVE_SCOPE records "
                    f"for {mainline_id} do not select exactly "
                    "one current ScopeRecord")
            selected.append(current[0])
        unknown = {}
        universe = [(b["mainline_id"],) for b in selected]
        if registry_records:
            live = sorted(
                {b["mainline_id"] for b in registry_records
                 if _registry_live_on(
                     b, business_date or "9999-12-31")})
            have = {b["mainline_id"] for b in selected}
            selected = [b for b in selected
                        if b["mainline_id"] in set(live)]
            unknown = {(mid,): "LIVE_SCOPE_RECORD_MISSING"
                       for mid in live if mid not in have}
            universe = [(mid,) for mid in live]
        return {"records": selected, "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": unknown,
                "section_date": business_date,
                "universe_keys": universe}
    if domain == "PRIOR_ROLE_T_MINUS_1":
        if prev_trade_date is None:
            # Round-13 residual fix batch 2, R1: the command leg
            # already fails closed here
            # (PRIOR_COMPANION_DATE_UNAVAILABLE); the
            # initialization leg silently fell back to the
            # shared records' key set as the universe -- the
            # same silent substitution, now refused identically.
            raise Slice2Blocked(
                "PRIOR_COMPANION_DATE_UNAVAILABLE",
                "SS2.2.4:the PRIOR_ROLE_T_MINUS_1 initialization "
                "universe is the T-1 companion live set; without "
                "the previous trading day from the pinned M01 "
                "calendar the section cannot be derived and "
                "fails closed, never from the records' key set")
        slots = {(b["mainline_id"], b["identity_cycle_id"], role)
                 for b in registry_records
                 if _registry_live_on(b, prev_trade_date)
                 for role in _ROLE_DOMAIN_SLOTS}
        unknown_reasons = {}
        for body in shared_role_records:
            if _record_object_key(body) not in slots or \
                    body["valid_from"] > prev_trade_date:
                continue
            _validate_tenure_end_shapes(body)
            # UB-13 (round-13 residual fix batch 4,
            # 7882421478 item 1): EVERY tenure of the shared
            # role baseline is a baseline tenure -- it carries
            # no CMD applied stamps by construction, so under
            # SS2.9.5 (g) its slot is rewritten UNKNOWN with
            # the frozen reason code and the tenure enters
            # NEITHER records NOR historical_records.  The
            # batch-3 form filed these bodies into the two
            # lists under a narrowed reading of the ruling;
            # the design admits no initialization exception.
            unknown_reasons[_record_object_key(body)] = \
                "BASELINE_CMD_TIME_UNAVAILABLE"
        return {"records": [], "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": unknown_reasons,
                "section_date": prev_trade_date,
                "universe_keys": sorted(slots)}
    if domain == "SAME_DAY_ROLE_AS_OF_T":
        unknown_reasons = {}
        for body in records:
            _validate_tenure_end_shapes(body)
            # UB-13 (round-13 residual fix batch 4,
            # 7882421478 item 1): as on the PRIOR leg, every
            # baseline tenure here is a UB-13 object -- its
            # slot is UNKNOWN with the frozen reason code and
            # the tenure enters NEITHER records NOR
            # historical_records.
            unknown_reasons[_record_object_key(body)] = \
                "BASELINE_CMD_TIME_UNAVAILABLE"
        # Round-13 residual fix batch 2, R1: the SAME_DAY
        # initialization universe is the SS2.2.4 full set --
        # the selected current registry bodies' Live mainlines
        # x the two role slots, union the baseline tenure keys
        # -- never the baseline records' key set alone (two
        # Live mainlines enumerate four slots even when the
        # role baseline carries a single tenure).
        universe = {_record_object_key(b) for b in records}
        by_mainline = {}
        for body in registry_records:
            by_mainline.setdefault(body["mainline_id"],
                                   []).append(body)
        for mainline_id in sorted(by_mainline):
            bodies = by_mainline[mainline_id]
            chosen = bodies[0] if len(bodies) == 1 else \
                _select_current_registry_record(
                    bodies, mainline_id=mainline_id)
            if chosen is not None and \
                    chosen.get("is_live") is True:
                universe |= {
                    (mainline_id, chosen["identity_cycle_id"],
                     role) for role in _ROLE_DOMAIN_SLOTS}
        return {"records": [], "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": unknown_reasons,
                "section_date": business_date,
                "universe_keys": sorted(
                    universe, key=_canonical_key_order)}
    if domain == "FORMAL_FADE_CMD":
        universe = {_record_object_key(b) for b in records}
        universe |= {(b["mainline_id"], b["identity_cycle_id"])
                     for b in registry_records}
        return {"records": list(records), "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": {},
                "section_date": business_date,
                "universe_keys": sorted(universe)}
    if domain == "FORMAL_ANNOTATION" and registry_records:
        live_cycles = sorted(
            {(b["mainline_id"], b["identity_cycle_id"])
             for b in registry_records
             if _registry_live_on(b, business_date or "9999-12-31")})
        live_set = set(live_cycles)
        kept = [b for b in records
                if _record_object_key(b) in live_set]
        return {"records": kept, "historical_records": [],
                "same_day_role_changes": [],
                "unknown_reasons": {},
                "section_date": business_date,
                "universe_keys": live_cycles}
    return {"records": list(records), "historical_records": [],
            "same_day_role_changes": [],
            "unknown_reasons": {},
            "section_date": business_date,
            "universe_keys": sorted(
                {_record_object_key(b) for b in records},
                key=_canonical_key_order)}


# SS7.4.1: the PersistedFormalHistorySnapshot content digest is
# computed over exactly these 28 envelope fields; content_digest
# itself is the only envelope field excluded.
_SNAPSHOT_DIGEST_KEYS = (
    "authorization_refs", "candidate_channel_status",
    "command_refs", "companion_snapshot_refs",
    "contains_same_day_t_cmd_changes", "coverage_enumeration",
    "coverage_items", "coverage_status", "cutoff_at",
    "diagnostics", "digest_schema_version", "environment_binding",
    "historical_records", "is_verified_legal_empty",
    "isolated_unconfirmed_candidates", "ledger_as_of",
    "origin_kind", "parent_snapshot_refs", "read_semantics",
    "records", "run_manifest_ref", "same_day_role_changes",
    "same_day_role_cmd_change_refs", "seed_provenance",
    "snapshot_as_of_basis", "snapshot_domain", "snapshot_version",
    "trade_date")
_SNAPSHOT_DIGEST_SCHEMA_VERSION = "CMD-SNAPSHOT-DIGEST-v1"


def _envelope_digest(envelope):
    """SS7.4.1 content digest over the frozen 28-field set
    (round-13 residual R2: the digest input is the envelope's
    own frozen fields, extracted by name -- any field outside
    the set, such as the storage-side revision counter, never
    enters the digest)."""
    fields = {key: envelope[key] for key in _SNAPSHOT_DIGEST_KEYS}
    return sha256_hex(canonical_encode(_tuplify(fields)))


def _coverage_diagnostics(domain, items):
    """SS9.3.1 Diagnostic records for the coverage reason codes
    an envelope carries (SS2.2.1: a reason_code is valid only
    with a corresponding Diagnostic in the same envelope)."""
    diagnostics = []
    seen = set()
    for item in items:
        code = item.get("reason_code")
        if not code or code in seen:
            continue
        seen.add(code)
        diagnostics.append({
            "code": code,
            "message": f"coverage of domain {domain} could not "
                       f"be verified for an enumerated object: "
                       f"{code}",
            "field": None,
            "key": tuple(item["object_key"]["components"]),
        })
    diagnostics.sort(key=lambda d: d["code"])
    return diagnostics


def _require_attested_coverage(domain, coverage):
    """SS2.14 / SS2.2.2 baseline coverage attestation, bound
    (round-13 residual fix batch 2, R1): the registrar stores
    exactly what the caller attests, and a VERIFIED attestation
    must BIND its enumeration -- a fixed, non-implicit
    enumeration_source_ref, the enumerated ObjectKey set in
    well-formed SS2.1 shape, and an enumeration_source_digest
    that recomputes over exactly that key set.  A bare status
    string certifies nothing and is refused, as is an UNKNOWN
    attestation carrying a fabricated source.  Returns the
    validated coverage_enumeration mapping."""
    if not isinstance(coverage, dict):
        raise CmdContractError(
            "SS2.14:baseline_coverage must be a record carrying "
            "coverage_enumeration; a missing coverage is refused, "
            "never defaulted to VERIFIED")
    extra_coverage = set(coverage) - set(
        _SNAPSHOT_COVERAGE_FIELDS)
    if extra_coverage:
        raise CmdContractError(
            "SS2.2.3:baseline_coverage carries fields outside "
            "the frozen SnapshotCoverage four-field set: "
            f"{sorted(extra_coverage, key=repr)}")
    enumeration = coverage.get("coverage_enumeration")
    if not isinstance(enumeration, dict):
        raise CmdContractError(
            "SS2.14:baseline_coverage.coverage_enumeration must "
            "be a record; a missing coverage is refused, never "
            "defaulted to VERIFIED")
    status = enumeration.get("enumeration_status")
    if status not in ("VERIFIED", "UNKNOWN"):
        raise CmdContractError(
            "SS2.14:baseline_coverage.coverage_enumeration."
            "enumeration_status must be an explicit caller "
            "attestation (VERIFIED or UNKNOWN); a missing "
            "coverage is refused, never defaulted to VERIFIED")
    # Round-13 residual fix batch 3 (supplementary group 3):
    # the attestation shape is closed on BOTH branches -- the
    # enumeration field set is the frozen five fields, and an
    # UNKNOWN attestation validates its enumerated keys and
    # its enumeration_is_empty equality exactly like a
    # VERIFIED one; returning after the ref / digest check
    # let garbage key shapes and non-bool is_empty values
    # through on the UNKNOWN branch, and a VERIFIED
    # attestation without enumeration_is_empty passed.
    extra = set(enumeration) - set(_COVERAGE_ENUMERATION_FIELDS)
    if extra:
        raise CmdContractError(
            "SS2.2.2:baseline_coverage.coverage_enumeration "
            "carries fields outside the closed five-field "
            f"set: {sorted(extra, key=repr)}")
    missing = set(_COVERAGE_ENUMERATION_FIELDS) - set(enumeration)
    if missing:
        raise CmdContractError(
            "SS2.2.2:baseline_coverage.coverage_enumeration "
            "is missing fields of the closed five-field set: "
            f"{sorted(missing, key=repr)}; an absent "
            "enumeration_source_ref / "
            "enumeration_source_digest field is not an "
            "attested None (round-13 residual fix batch 4, "
            "observation O1)")

    def attested_keys():
        raw_keys = enumeration.get("enumerated_object_keys")
        if not isinstance(raw_keys, (list, tuple)):
            raise CmdContractError(
                "SS2.2.2:a baseline attestation must bind its "
                "enumerated_object_keys")
        keys = []
        for entry in raw_keys:
            shape_error = _object_key_shape_error(entry, domain)
            if shape_error is not None:
                raise CmdContractError(
                    f"SS2.2.2:attested enumerated_object_keys: "
                    f"{shape_error}")
            keys.append(tuple(entry["components"]))
        if keys != sorted(set(keys), key=_canonical_key_order):
            raise CmdContractError(
                "SS2.2.2:attested enumerated_object_keys are "
                "not strictly ascending and unique in "
                "canonical order")
        if type(enumeration.get("enumeration_is_empty")) \
                is not bool or \
                enumeration["enumeration_is_empty"] != \
                (len(keys) == 0):
            raise CmdContractError(
                "SS2.2.2:attested enumeration_is_empty must "
                "be present as an exact boolean equal to the "
                "emptiness of the attested key set")
        return keys

    if status == "UNKNOWN":
        if enumeration.get("enumeration_source_ref") is not None \
                or enumeration.get(
                    "enumeration_source_digest") is not None:
            raise CmdContractError(
                "SS2.2.2:an UNKNOWN baseline attestation carrying "
                "an enumeration source ref or digest is refused")
        attested_keys()
        return enumeration
    ref = enumeration.get("enumeration_source_ref")
    if type(ref) is not str or not ref.strip() or \
            ref != ref.strip() or _is_implicit_ref(ref):
        raise CmdContractError(
            "SS2.2.2:a VERIFIED baseline attestation must bind a "
            "fixed, non-implicit, whitespace-unpadded "
            "enumeration_source_ref; a bare status string "
            "certifies nothing")
    digest = enumeration.get("enumeration_source_digest")
    if type(digest) is not str or not _SHA256_HEX_RE.match(digest):
        raise CmdContractError(
            "SS2.2.2:a VERIFIED baseline attestation must bind "
            "an enumeration_source_digest (64-character "
            "lowercase hex)")
    keys = attested_keys()
    if sha256_hex(canonical_encode(tuple(keys))) != digest:
        raise CmdContractError(
            "SS2.2.2:the attested enumeration_source_digest "
            "does not recompute over the attested "
            "enumerated_object_keys; the attestation is not "
            "content-bound and is refused")
    return enumeration


def _baseline_coverage_attestation(store, binding_digest, domain):
    """The domain baseline's full validated coverage attestation
    (round-13 residual fix batch 2, R1), read from the persisted
    baseline payload; a baseline whose stored attestation no
    longer validates fails the production closed."""
    baseline_row = _baseline_payload(store, binding_digest, domain)
    if baseline_row is None:
        raise Slice2Blocked(
            "BASELINE_COVERAGE_ATTESTATION_MISSING",
            f"SS2.2.2:no initialization baseline for {domain}; "
            "a VERIFIED enumeration cannot be produced")
    payload = _record_set(
        baseline_row["baseline_payload"],
        "an initialization baseline payload")
    raw_coverage = payload.get("baseline_coverage")
    coverage = {} if raw_coverage is None else _record_set(
        raw_coverage, "a baseline coverage record")
    try:
        return _require_attested_coverage(domain, coverage)
    except CmdContractError as exc:
        raise Slice2Blocked(
            "BASELINE_COVERAGE_ATTESTATION_INVALID",
            str(exc)) from exc


def _baseline_coverage_status(store, binding_digest, domain):
    """The domain baseline's coverage enumeration status (SS2.14),
    or None when the domain has no baseline."""
    baseline_row = _baseline_payload(store, binding_digest, domain)
    if baseline_row is None:
        return None
    payload = _record_set(
        baseline_row["baseline_payload"],
        "an initialization baseline payload")
    # Fix round 9 (A8-1): the inner members are read through
    # the same record-set discipline -- a baseline_coverage
    # or coverage_enumeration that is not a record (a bare
    # scalar, a string) fails closed with CmdContractError,
    # never a bare AttributeError from the .get chain; an
    # absent member still means no coverage recorded.
    raw_coverage = payload.get("baseline_coverage")
    coverage = {} if raw_coverage is None else _record_set(
        raw_coverage, "a baseline coverage record")
    raw_enumeration = coverage.get("coverage_enumeration")
    enumeration = {} if raw_enumeration is None else _record_set(
        raw_enumeration, "a baseline coverage enumeration")
    return enumeration.get("enumeration_status")


def _produce_snapshot(store, binding, *, domain, records, trade_date,
                      ledger_as_of, command_id, production_kind,
                      companion_refs=(), active_intermediate_refs=(),
                      section=None, authorization_refs=()):
    existing = store.fetch_rows(
        "snapshot_version_registry",
        {"environment_binding_digest": binding.binding_digest,
         "snapshot_domain": domain})
    revision = len(existing) + 1
    version = f"{domain}:v{revision}"
    basis = SNAPSHOT_AS_OF_BASIS[domain]
    if section is None:
        section = _initialization_section(domain, records)
    records = section["records"]
    historical_records = section["historical_records"]
    same_day_role_changes = section["same_day_role_changes"]
    # SS2.3.1 / TM-09a (Codex round-2 R2-01 item 3; round-13
    # fix batch 7): a T-1 domain envelope produced by the
    # INITIALIZATION leg must carry a ledger watermark whose
    # UTC+8 local date is STRICTLY BEFORE the section trade
    # date -- PRIOR_ROLE_T_MINUS_1 and ACTIVE_POOL_T_MINUS_1
    # are as-of the previous trading day by definition, and
    # the pre-fix producer passed _now() unconditionally, so a
    # T-1 envelope could claim a same-day (or later) watermark
    # and still verify.  The guard lives at this production
    # entrance (every initialization production funnels
    # through here); a violation fails the whole
    # initialization transaction closed with a stable code.
    # The frozen design states the rule but names no literal
    # code; the code below is implementation-chosen and is
    # named as such in the batch receipt.  The COMMAND leg is
    # not guarded here: its T-1 envelopes are produced at
    # cmd_applied_at on the command's own trade date by
    # design, and the T-1 discipline on that leg is the
    # record-level UB-12 gate, not an envelope watermark rule.
    if production_kind == "INITIALIZATION":
        # SS2.3.1 / TM-11 (round-13 fix batch 8, 7886681103
        # item 3): an initialization watermark may not exceed
        # the real assembly clock -- a future ledger_as_of
        # (injected directly, or paired with a future
        # trade_date) would let an envelope claim a ledger
        # state that cannot exist yet.  The frozen text
        # states the rule (ledger_as_of <= assembly clock)
        # but names no literal code; the code is
        # SELF-CHOSEN.
        if not isinstance(ledger_as_of, datetime) or \
                ledger_as_of.tzinfo is None or \
                ledger_as_of.utcoffset() is None:
            raise CmdContractError(
                "INITIALIZATION_LEDGER_AS_OF_MALFORMED:"
                "SS2.3.1:an INITIALIZATION envelope "
                "ledger_as_of must be a timezone-aware "
                f"datetime, got {ledger_as_of!r}")
        if ledger_as_of > _now():
            raise CmdContractError(
                "LEDGER_AS_OF_AFTER_ASSEMBLY_CLOCK:SS2.3.1:"
                f"{domain} initialization envelope "
                f"ledger_as_of {ledger_as_of.isoformat()} "
                "exceeds the real assembly clock (TM-11); "
                "the watermark comes from the approved "
                "manifest, never from a future clock")
    if production_kind == "INITIALIZATION" and \
            domain in _T_MINUS_1_DOMAINS:
        _t1_local = _local_date8(ledger_as_of)
        if _t1_local is None or not _t1_local < trade_date:
            raise CmdContractError(
                "T_MINUS_1_LEDGER_AS_OF_NOT_BEFORE_TRADE_DATE:"
                f"SS2.3.1:{domain} initialization envelope "
                f"ledger_as_of local date {_t1_local!r} must "
                f"be strictly before trade_date {trade_date!r} "
                "(TM-09a); the T-1 watermark comes from the "
                "approved manifest, never from the assembly "
                "clock")
    # SS2.2.2 / SS2.5 / SS6.5 (slice-2 fix round item 13, extended
    # by round 13 item 2 S2-01; round-13 residual R1): the
    # enumeration is VERIFIED only when the domain baseline
    # attests VERIFIED coverage -- an independent source.  It is
    # NEVER reverse-derived from the records the section happens
    # to carry (the pre-R1 `or bool(records)` leg did exactly
    # what SS2.2.2 forbids).  The universe always comes from the
    # SS2.2.4 reduction source.  An empty section with no
    # VERIFIED baseline stays UNKNOWN and
    # is_verified_legal_empty stays None -- never a fabricated
    # True.
    baseline_status = _baseline_coverage_status(
        store, binding.binding_digest, domain)
    enumeration_verified = baseline_status == "VERIFIED"
    enumeration_source_ref = (
        f"snapshot-reduction:{domain}:{ledger_as_of.isoformat()}")
    attested_enumeration = None
    if enumeration_verified:
        # Round-13 residual fix batch 3 (7881341400 item 1):
        # the attestation binding is validated on BOTH
        # production legs -- a VERIFIED enumeration, command
        # or initialization, rests on the baseline's bound
        # attestation (fixed non-implicit source ref,
        # well-formed key set, content digest over that set),
        # never on the bare baseline_status string, and the
        # attested source ref is carried into the envelope
        # verbatim on both legs; the producer never mints its
        # own ref for an attestation it did not make.  The
        # batch-2 form validated the attestation only on the
        # INITIALIZATION leg, so a command envelope's VERIFIED
        # enumeration rested on the bare status string and a
        # self-generated, self-referencing source ref.  The
        # INITIALIZATION leg additionally requires the
        # attested key set to equal the section universe
        # exactly (next block and the digest check after
        # construction); a COMMAND envelope enumerates its
        # own production universe, which the attestation is
        # not required to equal.
        attested_enumeration = _baseline_coverage_attestation(
            store, binding.binding_digest, domain)
        enumeration_source_ref = attested_enumeration[
            "enumeration_source_ref"]
    if production_kind == "INITIALIZATION" and \
            attested_enumeration is not None:
        # Round-13 residual fix batch 2, R1: an INITIALIZATION
        # envelope's VERIFIED enumeration is the baseline's
        # ATTESTED enumeration -- the attested key set must
        # equal the section universe exactly.
        attested_keys = {
            tuple(e["components"])
            for e in attested_enumeration[
                "enumerated_object_keys"]}
        if attested_keys != {tuple(k)
                             for k in section["universe_keys"]}:
            raise Slice2Blocked(
                "BASELINE_COVERAGE_KEY_SET_MISMATCH",
                f"SS2.2.2:the attested enumerated_object_keys "
                f"for {domain} do not equal the initialization "
                "section universe; the attestation does not "
                "cover this production and it fails closed")
    if production_kind != "INITIALIZATION" and \
            attested_enumeration is not None and \
            enumeration_verified:
        # SS2.2.2 / SS2.2.5 (Codex round-2 R2-01 item 4;
        # round-13 fix batch 7): a COMMAND-leg VERIFIED
        # enumeration must be provable from a FIXED source for
        # the CURRENT reduction universe.  The pre-fix leg
        # carried the baseline attestation ref verbatim while
        # _build_snapshot_coverage recomputed the digest over
        # the CURRENT universe -- an old ref paired with a new
        # digest, a proof chain nobody can recompute.  The
        # fixed source here is the combination the corrected
        # dispatch names: the baseline attestation PLUS the
        # persisted domain event ledger up to this envelope's
        # watermark.  The attestation alone proves the
        # universe when the key sets are equal; when they
        # differ, every key in the symmetric difference must be
        # touched by a ledger event of this domain at or
        # before the watermark (creations and removals alike
        # are ledger events), and the envelope then carries
        # the COMBINED source ref verbatim with the digest
        # recomputed over the current universe -- both legs of
        # the combination are fixed, persisted and recomputable.
        # A difference the ledger cannot explain degrades the
        # enumeration to UNKNOWN (the attested ref is dropped,
        # never paired with a digest it does not prove).
        _attested_keys = {
            tuple(entry["components"]) for entry in
            attested_enumeration["enumerated_object_keys"]}
        _universe_keys = {
            tuple(key) for key in section["universe_keys"]}
        if _attested_keys != _universe_keys:
            _touched_keys = set()
            for _ledger_row in store.fetch_rows(
                    "domain_event_ledger",
                    {"environment_binding_digest":
                     binding.binding_digest,
                     "snapshot_domain": domain}):
                if _ledger_row["cmd_applied_at"] <= ledger_as_of:
                    # The ledger stores object_key in two
                    # shapes (the flat component list and the
                    # (domain, components) pair form of the
                    # companion insert leg); normalize both to
                    # the component tuple.
                    _ok = _ledger_row["object_key"]
                    if isinstance(_ok, (list, tuple)) and \
                            len(_ok) == 2 and \
                            isinstance(_ok[1], (list, tuple)) and \
                            _ok[0] == domain:
                        _touched_keys.add(tuple(_ok[1]))
                    else:
                        _touched_keys.add(tuple(_ok))
            if domain != "REGISTRY_LIVE_IDENTITY":
                # SS2.2.4 (round-13 fix batch 8, 7886550728
                # item 1): the section universes of LIVE_SCOPE,
                # FORMAL_FADE_CMD, FORMAL_ANNOTATION and the
                # two role domains are DEFINED over the
                # identity ledger / companion identity set,
                # not over their own domain ledger -- a second
                # mainline established by an ESTABLISH writes
                # NO event into those domains' ledgers, so a
                # same-domain touched set can never explain
                # the growth and every post-growth envelope
                # degraded to UNKNOWN (the pre-fix claim that
                # uncovered growth was unreachable through the
                # production entrance was wrong: ESTABLISH is
                # the production entrance, and the growth is
                # its direct output).  The touched set
                # therefore also carries the REGISTRY-domain
                # ledger events at or before the watermark,
                # projected onto the target domain exactly as
                # SS2.2.4 defines its universe source: the
                # Scope universe is the companion live
                # mainline set; the fade / annotation
                # universes are the identity ledger's full
                # (mainline_id, identity_cycle_id) set; the
                # role universes are the live mainline set
                # crossed with the two formal slots.  The pool
                # domains' universes are defined over the pool
                # ledger itself, so no identity projection
                # applies to them.
                for _id_row in store.fetch_rows(
                        "domain_event_ledger",
                        {"environment_binding_digest":
                         binding.binding_digest,
                         "snapshot_domain":
                         "REGISTRY_LIVE_IDENTITY"}):
                    if _id_row["cmd_applied_at"] > ledger_as_of:
                        continue
                    _ok = _id_row["object_key"]
                    if isinstance(_ok, (list, tuple)) and \
                            len(_ok) == 2 and \
                            isinstance(_ok[1], (list, tuple)) and \
                            isinstance(_ok[0], str):
                        _components = tuple(_ok[1])
                    elif isinstance(_ok, (list, tuple)):
                        _components = tuple(_ok)
                    else:
                        continue
                    if not _components or \
                            type(_components[0]) is not str:
                        continue
                    _ml = _components[0]
                    if domain == "LIVE_SCOPE":
                        _touched_keys.add((_ml,))
                        continue
                    if domain not in (
                            "FORMAL_FADE_CMD",
                            "FORMAL_ANNOTATION",
                            "PRIOR_ROLE_T_MINUS_1",
                            "SAME_DAY_ROLE_AS_OF_T"):
                        continue
                    _id_body = _record_set(
                        _id_row["event_body"],
                        "a registry ledger event body")
                    _cycle = _id_body.get("identity_cycle_id")
                    if type(_cycle) is not str:
                        continue
                    if domain in ("FORMAL_FADE_CMD",
                                  "FORMAL_ANNOTATION"):
                        _touched_keys.add((_ml, _cycle))
                    else:
                        for _slot in _ROLE_DOMAIN_SLOTS:
                            _touched_keys.add(
                                (_ml, _cycle, _slot))
            if (_universe_keys ^ _attested_keys) <= _touched_keys:
                enumeration_source_ref = (
                    f"{attested_enumeration['enumeration_source_ref']}"
                    f"+ledger@{ledger_as_of.isoformat()}")
            else:
                enumeration_verified = False
    enumeration, coverage, coverage_status, \
        is_verified_legal_empty = _build_snapshot_coverage(
            domain, universe_keys=section["universe_keys"],
            records=records, historical_records=historical_records,
            snapshot_version=version,
            ledger_as_of_iso=ledger_as_of.isoformat(),
            enumeration_verified=enumeration_verified,
            enumeration_source_ref=enumeration_source_ref,
            unknown_reasons=section.get("unknown_reasons"))
    if production_kind == "INITIALIZATION" and \
            attested_enumeration is not None and \
            enumeration["enumeration_source_digest"] != \
            attested_enumeration["enumeration_source_digest"]:
        raise Slice2Blocked(
            "BASELINE_COVERAGE_DIGEST_MISMATCH",
            f"SS2.2.2:the produced enumeration digest for "
            f"{domain} diverges from the attested "
            "enumeration_source_digest; production fails closed")
    diagnostics = _coverage_diagnostics(domain, coverage)
    _validate_snapshot_coverage(
        domain, enumeration=enumeration, items=coverage,
        records=records, historical_records=historical_records,
        same_day_role_changes=same_day_role_changes,
        coverage_status=coverage_status,
        is_verified_legal_empty=is_verified_legal_empty,
        diagnostics=diagnostics,
        cutoff_at=ledger_as_of.isoformat(),
        section_date=section.get("section_date"),
        section_valid_date=section.get("section_valid_date"),
        trade_date=trade_date)
    companion_refs = [dict(r) for r in companion_refs]
    change_refs = sorted(
        b["role_change_event_id"] for b in same_day_role_changes)
    if not authorization_refs:
        raise CmdContractError(
            "SS2.3.1: authorization_refs must be a non-empty list "
            f"for every production; none was supplied for {domain}")
    # SS5.1 parent chain: the immediately preceding version of
    # this domain under the same binding (empty for the
    # INITIALIZATION production, which has no predecessor).
    parent_refs = []
    if production_kind != "INITIALIZATION" and existing:
        parent_row = sorted(
            existing, key=lambda r: r["revision"])[-1]
        parent_stored = store.fetch_one(
            "formal_history_snapshot",
            {"environment_binding_digest": binding.binding_digest,
             "snapshot_domain": domain,
             "snapshot_version": parent_row["snapshot_version"]})
        parent_env = parent_stored["snapshot"] \
            if parent_stored is not None else {}
        parent_trade_date = parent_row["trade_date"]
        if type(parent_trade_date) is not str:
            parent_trade_date = parent_trade_date.isoformat()
        parent_refs = [{
            "snapshot_domain": domain,
            "snapshot_version": parent_row["snapshot_version"],
            "trade_date": parent_trade_date,
            "snapshot_as_of_basis":
                parent_row["snapshot_as_of_basis"],
            "ledger_as_of": parent_env.get("ledger_as_of"),
            "content_digest": parent_row["content_digest"],
        }]
    # SS2.4 contains_same_day_t_cmd_changes derivation, per
    # domain -- never one blanket rule (round-13 residual R2,
    # completed by fix batch 2 ruling (a)): SAME_DAY reads its
    # change refs, the two T-1 domains are always False, and
    # the remaining domains derive from the ENVELOPE'S OWN
    # records' origin / last-change applied stamps against the
    # envelope trade_date -- never from a domain-wide ledger
    # scan.
    if domain == "SAME_DAY_ROLE_AS_OF_T":
        contains_same_day = len(change_refs) > 0
    elif domain in _T_MINUS_1_DOMAINS:
        contains_same_day = False
    else:
        contains_same_day = _section_records_changed_on(
            section, trade_date)
    envelope = {
        "snapshot_domain": domain,
        "snapshot_version": version,
        "trade_date": trade_date,
        "snapshot_as_of_basis": basis,
        "ledger_as_of": ledger_as_of.isoformat(),
        "cutoff_at": ledger_as_of.isoformat(),
        # SS2.3.1 (round-13 residual fix batch 2, R2): the
        # persisted envelope is exactly the 28 SS7.4.1 digest
        # fields plus content_digest -- the storage-side
        # revision counter and the read projection's
        # active_intermediate_state_refs are NOT envelope
        # fields (the revision lives on the registry row, the
        # intermediate disclosure on the read projection), and
        # environment_binding carries its five fields including
        # binding_digest.
        "environment_binding": {
            **binding.as_fields(),
            "binding_digest": binding.binding_digest},
        "parent_snapshot_refs": parent_refs,
        "command_refs": [command_id]
            if production_kind == "COMMAND" else [],
        "authorization_refs": list(authorization_refs),
        "run_manifest_ref": command_id
            if production_kind == "INITIALIZATION" else None,
        "seed_provenance": None,
        "origin_kind": production_kind,
        "read_semantics": "CURRENT_READ",
        "records": records,
        "historical_records": historical_records,
        "same_day_role_changes": same_day_role_changes,
        "same_day_role_cmd_change_refs": change_refs,
        "contains_same_day_t_cmd_changes": contains_same_day,
        "isolated_unconfirmed_candidates": [],
        "candidate_channel_status": None,
        "coverage_items": coverage,
        "coverage_enumeration": enumeration,
        "coverage_status": coverage_status,
        "is_verified_legal_empty": is_verified_legal_empty,
        "diagnostics": diagnostics,
        "digest_schema_version": _SNAPSHOT_DIGEST_SCHEMA_VERSION,
        # SS6.11.1 (fix round item 13): EnvelopeCompanionRef carries
        # no counterpart digest.  The intermediate disclosure
        # (active_intermediate_refs, still received from the
        # caller) belongs to the SS2.3.2 read projection, not
        # to the persisted envelope (fix batch 2, R2).
        "companion_snapshot_refs": companion_refs,
    }
    content_digest = _envelope_digest(envelope)
    envelope["content_digest"] = content_digest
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
        # SS7.5 second storage leg (fix round item 6): the registry
        # row itself carries the section content_digest, so the
        # three-way comparison has a real third leg.
        "content_digest": content_digest,
        "trade_date": trade_date,
        "snapshot_as_of_basis": basis,
        "companion_refs": companion_refs,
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


def _parse_companion_expectations(raw) -> list:
    """Draft companion_expectations (SS6.11.1 nine-field tuples),
    JSON-round-trip normalised.  Malformed shapes fail closed."""
    out = []
    for entry in raw or ():
        items = tuple(entry)
        if len(items) != 9:
            raise Slice2Blocked(
                "COMPANION_EXPECTATION_MALFORMED",
                "SS6.11.1:CompanionExpectation entries must have "
                f"exactly 9 fields, got {len(items)}")
        out.append(tuple(
            list(v) if isinstance(v, list) else v for v in items))
    return out


def _companion_bindings(store, binding, *, expectations, produced,
                        pre_versions, approval_id,
                        produced_trade_date):
    """SS6.11.1 true binding (slice-2 fix round item 13): every
    binding comes from a draft companion_expectation, exactly.
    CARRIED_VERSION binds the expectation's pinned version (which
    must exist in SnapshotVersionRegistry -- ``latest`` is never
    consulted); PRODUCED_IN_TRANSACTION binds this transaction's
    own produced version and checks expected_parent_version against
    the pre-transaction latest.  Returns (bindings, refs_by_domain)
    where bindings are CompanionBindingRecord tuples (the only
    carrier of the counterpart content_digest and of
    relation_authorization_ref = this approval_id) and
    refs_by_domain maps each produced domain to its
    EnvelopeCompanionRef list (no digests)."""
    produced_map = {d: (v, dg) for d, v, dg in produced}
    bindings = []
    refs_by_domain = {}
    for exp in expectations:
        (domain, role, basis, expectation_kind, _tdk,
         explicit_trade_date, carried_version, expected_parent,
         temporal_mode) = exp
        domain = str(domain)
        if basis != SNAPSHOT_AS_OF_BASIS.get(domain):
            raise Slice2Blocked(
                "COMPANION_BASIS_MISMATCH",
                f"SS6.11.1:companion basis for {domain} must equal "
                f"the domain fixed basis {SNAPSHOT_AS_OF_BASIS.get(domain)}")
        if expectation_kind == "CARRIED_VERSION":
            if carried_version is None or carried_version == "latest":
                raise Slice2Blocked(
                    "COMPANION_CARRIED_VERSION_UNPINNED",
                    "SS6.11.1:CARRIED_VERSION requires an explicit "
                    "carried_snapshot_version; latest is forbidden")
            if domain in produced_map:
                raise Slice2Blocked(
                    "COMPANION_KIND_DOMAIN_CONFLICT",
                    f"SS6.11.1:{domain} is produced in this "
                    "transaction and cannot also be carried")
            registry_row = store.fetch_one(
                "snapshot_version_registry",
                {"environment_binding_digest": binding.binding_digest,
                 "snapshot_domain": domain,
                 "snapshot_version": carried_version})
            if registry_row is None:
                raise Slice2Blocked(
                    "COMPANION_CARRIED_VERSION_MISSING",
                    f"SS6.11.1:carried version {carried_version} of "
                    f"{domain} does not exist in "
                    "SnapshotVersionRegistry; binding fails closed")
            stored = store.fetch_one(
                "formal_history_snapshot",
                {"environment_binding_digest": binding.binding_digest,
                 "snapshot_domain": domain,
                 "snapshot_version": carried_version})
            if stored is None:
                raise Slice2Blocked(
                    "COMPANION_CARRIED_VERSION_MISSING",
                    f"SS6.11.1:carried snapshot {domain} "
                    f"{carried_version} is missing")
            envelope = stored["snapshot"]
            if explicit_trade_date is not None and                     str(explicit_trade_date) !=                     str(envelope["trade_date"]):
                raise Slice2Blocked(
                    "COMPANION_TRADE_DATE_MISMATCH",
                    "SS6.11.1:explicit_trade_date must equal the "
                    "carried version's envelope trade_date")
            bound_version = carried_version
            bound_digest = stored["content_digest"]
            bound_trade_date = envelope["trade_date"]
        elif expectation_kind == "PRODUCED_IN_TRANSACTION":
            if domain not in produced_map:
                raise Slice2Blocked(
                    "COMPANION_PRODUCED_NOT_IN_TRANSACTION",
                    f"SS6.11.1:{domain} is declared "
                    "PRODUCED_IN_TRANSACTION but this transaction "
                    "produced no such domain")
            if expected_parent is not None and                     expected_parent != pre_versions.get(domain):
                raise Slice2Blocked(
                    "COMPANION_PARENT_VERSION_MISMATCH",
                    f"SS6.11.1:expected_parent_version "
                    f"{expected_parent} != the pre-transaction "
                    f"latest {pre_versions.get(domain)} for {domain}")
            bound_version, bound_digest = produced_map[domain]
            bound_trade_date = produced_trade_date
        else:
            raise Slice2Blocked(
                "COMPANION_KIND_OUT_OF_SET",
                f"SS6.11.1:expectation_kind={expectation_kind}")
        bindings.append((
            domain, role, basis, bound_trade_date, bound_version,
            bound_digest, temporal_mode, approval_id))
        ref = {"domain": domain, "role_in_joint_read": role,
               "basis": basis, "trade_date": bound_trade_date,
               "snapshot_version": bound_version,
               "temporal_binding_mode": temporal_mode}
        for produced_domain, _v, _dg in produced:
            if produced_domain != domain:
                refs_by_domain.setdefault(produced_domain, []).append(ref)
    return tuple(bindings), refs_by_domain


def _pair_plan_to_specs(lock_specs, effect_refs, plan_events, *,
                        command_kind):
    """Fix round 3 item 1: pair plan effects / events to the
    W_lock specs by (object_kind, domain, expected_key) instead
    of by position.  The planner emits non-fade pool exits in
    segment_id order while derive_expected_effect_specs sorts
    specs by canonical key; when the two orders disagree
    (multi-segment EXIT_LIVE), positional pairing falsely raised
    EFFECT_KEY_MISMATCH on a legal write set.  Pairing never
    reorders plan["events"] itself -- event emission order is
    untouched; only the binding comparison pairs by key.  A spec
    whose key cannot match a plan key (the ESTABLISH
    EstablishTargetKey resolves through the plan's own bindings)
    falls back to the first unused pair of the same
    (object_kind, domain), preserving the previous behaviour
    there."""
    pairs = list(zip(effect_refs, plan_events))
    used = [False] * len(pairs)
    ordered = []
    for spec in lock_specs:
        s_kind, s_domain, s_key = spec[0], spec[1], spec[3]
        chosen = None
        if command_kind != "ESTABLISH_MAINLINE":
            for idx, (effect, _event) in enumerate(pairs):
                if used[idx] or effect[0] != s_kind or \
                        effect[1] != s_domain:
                    continue
                if _spec_norm(effect[3]) == s_key:
                    chosen = idx
                    break
        if chosen is None:
            for idx, (effect, _event) in enumerate(pairs):
                if not used[idx] and effect[0] == s_kind and \
                        effect[1] == s_domain:
                    chosen = idx
                    break
        if chosen is None:
            return tuple(effect_refs), tuple(plan_events)
        used[chosen] = True
        ordered.append(pairs[chosen])
    return (tuple(effect for effect, _event in ordered),
            tuple(event for _effect, event in ordered))


_WRITE_SET_SAVEPOINT = "cmd_slice2_write_set"


def _open_write_set_savepoint(store):
    """Open the write-set savepoint on the ambient transaction
    connection; False when the store is not inside a transaction
    (the savepoint discipline belongs to the caller's
    transaction, exactly like the write set itself)."""
    if getattr(store, "_ambient", None) is None:
        return False
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(f"SAVEPOINT {_WRITE_SET_SAVEPOINT}")
    return True


def _rollback_write_set_savepoint(store):
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"ROLLBACK TO SAVEPOINT {_WRITE_SET_SAVEPOINT}")


def apply_write_set(service, *, draft, approval, executor) -> dict:
    """SS7.3 main-transaction write set.  Runs inside the caller's
    environment-lock transaction; Slice2Blocked raised during the
    validation phase (before the attempt is registered) is finalised
    by the caller, everything after attempt registration either
    commits whole or rolls back whole.

    Round-13 residual fix batch 2, item 1: the caller's BLOCKED
    finalisation commits in the SAME transaction, so a
    Slice2Blocked raised AFTER the attempt / events /
    intermediates / projections / snapshots were written (the
    companion-binding and coverage-validation legs) used to
    commit the half-finished write set alongside the BLOCKED
    terminal trio.  The body therefore runs under a savepoint:
    on Slice2Blocked the write set is rolled back to the
    savepoint first, and only the caller's BLOCKED trio (its own
    fresh attempt, the command-ledger BLOCKED row and the audit
    row) reaches the commit."""
    store = service._store
    savepoint_open = _open_write_set_savepoint(store)
    try:
        return _apply_write_set_body(
            service, draft=draft, approval=approval,
            executor=executor)
    except Slice2Blocked:
        if savepoint_open:
            _rollback_write_set_savepoint(store)
        raise


def _attach_cmd_record_header(event_kind, domain, body, *, state,
                              command_id, approval_ref, cmd_applied_at,
                              mutation):
    """SS2.1 / SS2.1.1 write-port generation of the 14-field
    UnifiedFormalRecordHeader (CMD fractal) for every formal record /
    event emitted by a command transaction.

    On UPDATE of a prior CMD-provenance record, ``origin_command_id``,
    ``origin_approval_ref`` and ``origin_cmd_applied_at`` are preserved
    verbatim (SS2.1: never overwritten on subsequent updates); on CREATE
    or first CMD mutation of an INITIALIZATION_BASELINE record (pending
    ruling RH-REG-01), origin equals the applying command.
    """
    if event_kind not in HEADER_CARRYING_OBJECT_KINDS:
        return body
    origin_cmd = command_id
    origin_app = approval_ref
    origin_at = cmd_applied_at
    if mutation == "UPDATE":
        prior = None
        if event_kind == "REGISTRY_RECORD":
            prior = state["registry"].get(body.get("mainline_id"))
        elif event_kind == "SCOPE_RECORD":
            prior = state["scopes"].get(body.get("mainline_id"))
        elif event_kind == "ROLE_TENURE":
            prior = state["tenures"].get(body.get("role_record_id"))
        if isinstance(prior, dict) and \
                prior.get("record_provenance_kind") == "CMD":
            prior_hdr = extract_record_header(
                prior, object_kind=event_kind, domain=domain)
            origin_cmd = prior_hdr.origin_command_id
            origin_app = prior_hdr.origin_approval_ref
            origin_at = prior_hdr.origin_cmd_applied_at
    header = UnifiedFormalRecordHeader.for_cmd(
        origin_command_id=origin_cmd,
        origin_approval_ref=origin_app,
        origin_cmd_applied_at=origin_at,
        last_change_command_id=command_id,
        last_change_approval_ref=approval_ref,
        last_change_cmd_applied_at=cmd_applied_at,
        record_source=RECORD_SOURCE_BY_OBJECT_KIND[event_kind],
        object_kind=event_kind,
        domain=domain,
    )
    return {**strip_record_header(body), **header.to_json_dict()}


def _attach_baseline_record_header(domain, kind, record, *, spec,
                                   initialization_manifest_id):
    """SS2.1 / SS2.1.1 write-port generation / verification of the
    14-field UnifiedFormalRecordHeader (INITIALIZATION_BASELINE fractal)
    during initialization baseline registration."""
    source_refs = list(spec.get("source_asset_refs") or ())
    source_digests = list(spec.get("source_digests") or ())
    if not source_refs or len(source_refs) != len(source_digests):
        raise CmdContractError(
            f"SS2.1/SS2.14:{domain} CONSTRUCTED_RECORDS baseline "
            "requires non-empty equal-length source_asset_refs and "
            "source_digests to generate INITIALIZATION_BASELINE record "
            "headers")
    present_hdr_keys = set(record.keys()) & RECORD_HEADER_FIELD_SET
    if present_hdr_keys:
        if present_hdr_keys != RECORD_HEADER_FIELD_SET:
            raise CmdContractError(
                f"SS2.1:{domain} baseline {kind} carries a partial "
                "UnifiedFormalRecordHeader; missing="
                f"{sorted(RECORD_HEADER_FIELD_SET - present_hdr_keys)}")
        header = extract_record_header(
            record, object_kind=kind, domain=domain)
        if header.record_provenance_kind != "INITIALIZATION_BASELINE":
            raise CmdContractError(
                f"SS2.1:{domain} baseline {kind} must carry "
                "record_provenance_kind='INITIALIZATION_BASELINE', got "
                f"{header.record_provenance_kind!r}")
        if header.initialization_manifest_ref != initialization_manifest_id:
            raise CmdContractError(
                f"SS2.1:{domain} baseline {kind} "
                f"initialization_manifest_ref="
                f"{header.initialization_manifest_ref!r} != "
                f"{initialization_manifest_id!r}")
        if (header.baseline_source_ref, header.baseline_source_digest) \
                not in set(zip(source_refs, source_digests)):
            raise CmdContractError(
                f"SS2.1:{domain} baseline {kind} (baseline_source_ref, "
                "baseline_source_digest) not in spec source_asset_refs / "
                "source_digests")
        return {**strip_record_header(record), **header.to_json_dict()}
    header = UnifiedFormalRecordHeader.for_baseline(
        baseline_source_ref=source_refs[0],
        baseline_source_digest=source_digests[0],
        initialization_manifest_ref=initialization_manifest_id,
        record_source=RECORD_SOURCE_BY_OBJECT_KIND[kind],
        object_kind=kind,
        domain=domain,
    )
    return {**record, **header.to_json_dict()}


def _apply_write_set_body(service, *, draft, approval,
                          executor) -> dict:
    store = service._store
    binding = service._binding
    kind = draft["command_kind"]
    payload_fields = draft["payload"]
    try:
        typed = _payload_mapping(payload_fields.get("typed_payload") or ())
    except CmdContractError as exc:
        raise Slice2Blocked("PAYLOAD_RECORD_HEADER_FORBIDDEN", str(exc))
    # Slice-2 fix round item 12: the execution entry refuses
    # group-shaped and catchup-locked drafts outright (the caller
    # finalises the audited BLOCKED trio); the write set never
    # silently rewrites command_group_id to None.
    if draft.get("command_group_id") is not None:
        raise Slice2Blocked(
            "GROUP_COMMAND_EXECUTION_FORBIDDEN",
            "SS3.2/SS3.8:CommandGroup execution stays fail-closed "
            "in this slice; a group member draft cannot execute as "
            "a single command")
    if payload_fields.get("catchup_locked"):
        raise Slice2Blocked(
            "CATCHUP_LOCKED_EXECUTION_FORBIDDEN",
            "SS3.12:a catchup_locked draft is BLOCKED at the "
            "execution entry; catch-up production stays closed")
    business_date = payload_fields["business_effective_date"]
    if isinstance(business_date, datetime):
        business_date = business_date.date().isoformat()
    calendar = getattr(service, "_calendar_port", None)
    calendar_prev = None
    if calendar is not None and kind == "REPLACE_ROLE":
        day = calendar(business_date)
        if day is not None:
            calendar_prev = day[1]
    # SS2.11.1 full binding (fix round item 3): the draft's frozen
    # ExpectedEffectSpec set must equal the in-lock derivation
    # EXACTLY -- expected_key / expected_object_id / typed_body /
    # body_digest included; less or more is BLOCKED.
    draft_specs_raw = payload_fields.get("expected_effect_specs") or []
    if not draft_specs_raw:
        raise Slice2Blocked(
            "SPEC_DERIVATION_MISSING",
            "SS2.11.1:the draft carries no frozen expected_effect_"
            "specs; the write set cannot bind W_lock to W_draft")
    try:
        draft_specs = normalize_effect_specs(draft_specs_raw)
    except CmdContractError as exc:
        raise Slice2Blocked("SPEC_DERIVATION_MALFORMED", str(exc))
    lock_specs = derive_expected_effect_specs(
        kind, typed, business_effective_date=business_date,
        calendar_prev=calendar_prev,
        derivation_context=service._derivation_context(payload_fields))
    if draft_specs != lock_specs:
        raise Slice2Blocked(
            "SPEC_DERIVATION_MISMATCH",
            f"SS2.11.1:W_lock {lock_specs} != W_draft {draft_specs}")
    cmd_applied_at = _db_now(store)
    # SS2.3.1 (round-13 residual fix batch 2, ruling (a)): a
    # COMMAND envelope's trade_date is the UTC+8 local date of
    # its own cmd_applied_at -- never the business_effective_date
    # (a backdated command applied today produces today's
    # envelope, and its produced companion refs bind the same
    # date).
    applied_date = _local_date8(cmd_applied_at)
    # TM-03 (round-13 residual fix batch 3, supplementary
    # group 2): a future-effective command -- its
    # business_effective_date after the applied local date --
    # is BLOCKED at the execution entry: it is never planned,
    # never persisted and enters no snapshot section (frozen
    # design SS3.11 TM-03; the in-lock verification
    # business_effective_date <= local_date_utc8(cmd_applied_at)).
    _business_iso = business_date if isinstance(
        business_date, str) else business_date.isoformat()
    if _business_iso > applied_date:
        raise Slice2Blocked(
            "FUTURE_BUSINESS_EFFECTIVE_DATE",
            "TM-03:business_effective_date "
            f"{_business_iso} is after the applied local "
            f"date {applied_date}; a future-effective command "
            "is BLOCKED, never persisted and enters no "
            "snapshot section")
    state = _reduce(store, binding.binding_digest)
    ctx = {
        "store": store, "binding_digest": binding.binding_digest,
        "fixed_asset_port": getattr(
            service, "_fixed_asset_port", None),
        "environment_kind": binding.environment_kind,
        "typed": typed, "state": state,
        "business_date": business_date,
        "cmd_applied_at": cmd_applied_at,
        "command_id": draft["command_id"],
        "command_group_id": draft.get("command_group_id"),
        "command_kind": kind,
        "calendar": calendar,
        "active_intermediates": _active_intermediates(
            store, binding.binding_digest),
        "latest_snapshot_version": lambda domain:
            _latest_snapshot_version(store, binding.binding_digest,
                                     domain),
    }
    plan = _PLANNERS[kind](ctx)
    # Fix round item 2: the plan's effect set must equal W_lock in
    # count, order, kind, domain, draft-known object ids and every
    # non-lock-derived typed_body field -- an APPLIED command can
    # never land more (or fewer, or different) effects than its
    # frozen spec set.
    effect_refs = tuple(plan["effect_refs"])
    plan_events = tuple(plan["events"])
    if len(effect_refs) != len(lock_specs) or \
            len(plan_events) != len(lock_specs):
        raise Slice2Blocked(
            "EFFECT_SET_MISMATCH",
            f"SS2.11.1:plan effects {len(effect_refs)} != W_lock "
            f"{len(lock_specs)}")
    effect_refs, plan_events = _pair_plan_to_specs(
        lock_specs, effect_refs, plan_events, command_kind=kind)
    # Fix round 2 group 2: the binding now compares the design
    # expected_key itself (the ESTABLISH EstablishTargetKey resolves
    # through the plan's own binding to the real ObjectKey), the
    # group-local spec_ordinal, and the FULL typed_body -- every
    # non-lock-derived field exactly, and no plan field outside the
    # spec field set plus its lock-derived fields.
    group_ordinals: dict = {}
    for ordinal, (spec, effect, event) in enumerate(
            zip(lock_specs, effect_refs, plan_events)):
        (s_kind, s_domain, s_ordinal, s_key, s_object_id,
         s_body, _s_digest, s_lock_keys) = spec
        if effect[0] != s_kind or effect[1] != s_domain:
            raise Slice2Blocked(
                "EFFECT_SET_MISMATCH",
                f"SS2.11.1:plan effect {ordinal} is "
                f"{effect[0]}/{effect[1]}, W_lock says "
                f"{s_kind}/{s_domain}")
        resolved_key = effect[3]
        if kind != "ESTABLISH_MAINLINE" and \
                _spec_norm(resolved_key) != s_key:
            raise Slice2Blocked(
                "EFFECT_KEY_MISMATCH",
                f"SS2.11.1:plan effect {ordinal} object key "
                f"{resolved_key} != expected_key {s_key}")
        if _spec_norm(event[1]) != _spec_norm(resolved_key):
            raise Slice2Blocked(
                "EFFECT_KEY_MISMATCH",
                f"SS2.11.1:plan event {ordinal} object key "
                f"{event[1]} != effect ref key {resolved_key}")
        group_key = (s_kind, s_domain, s_key)
        expected_ordinal = group_ordinals.get(group_key, 0)
        group_ordinals[group_key] = expected_ordinal + 1
        if s_ordinal != expected_ordinal:
            raise Slice2Blocked(
                "EFFECT_SET_MISMATCH",
                f"SS2.11.1:plan effect {ordinal} group-local "
                f"spec_ordinal is {expected_ordinal}, W_lock says "
                f"{s_ordinal}")
        if s_object_id is not None and effect[2] != s_object_id:
            raise Slice2Blocked(
                "EFFECT_OBJECT_ID_MISMATCH",
                f"SS2.11.1:plan effect {ordinal} object id "
                f"{effect[2]} != expected_object_id {s_object_id}")
        body = event[4]
        # A lock-derived field is exempt under BOTH its spec name
        # and its plan-body name (LOCK_DERIVED_FIELD_ALIASES maps
        # e.g. the ESTABLISH lock name allocated_mainline_id to
        # the body field mainline_id, and the REPLACE new-segment
        # lock name new_role_record_id to role_record_id; where
        # both sides share the name, as in ROLE_CHANGE_EVENT, the
        # union still covers it).
        lock_fields = set(s_lock_keys) | {
            LOCK_DERIVED_FIELD_ALIASES.get(k, k) for k in s_lock_keys}
        spec_fields = {field for field, _v in s_body}
        extra_fields = set(body) - spec_fields - lock_fields
        if extra_fields:
            raise Slice2Blocked(
                "EFFECT_BODY_MISMATCH",
                f"SS2.11.1:plan effect {ordinal} body carries "
                f"fields outside the spec field set and its "
                f"lock-derived fields: {sorted(extra_fields)}")
        for field, expected in s_body:
            if field in lock_fields:
                continue
            if field not in body or \
                    _spec_norm(body.get(field)) != expected:
                raise Slice2Blocked(
                    "EFFECT_BODY_MISMATCH",
                    f"SS2.11.1:plan effect {ordinal} field {field} "
                    f"is {body.get(field)!r}, typed_body binds "
                    f"{expected!r}")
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
    headed_pool_bodies = {}
    for domain, object_key, event_kind, mutation, body in \
            plan["events"]:
        effective_body = _attach_cmd_record_header(
            event_kind, domain, body, state=state,
            command_id=draft["command_id"],
            approval_ref=approval["approval_id"],
            cmd_applied_at=cmd_applied_at,
            mutation=mutation)
        if event_kind == "POOL_QUALIFICATION_RECORD":
            headed_pool_bodies[
                effective_body["qualification_segment_id"]] = effective_body
        event_ids.append(_emit_event(
            store, binding, executor, command_id=draft["command_id"],
            domain=domain, object_key=object_key,
            event_kind=event_kind, mutation=mutation,
            body=effective_body,
            cmd_applied_at=cmd_applied_at))
    for registration in plan.get("intermediates_add", []):
        store.insert_row("intermediate_state_registration", registration)
    for registration, condition in plan.get("intermediates_release", []):
        _release_intermediate(
            store, binding, registration=registration,
            condition=condition, command_id=draft["command_id"],
            cmd_applied_at=cmd_applied_at)
    for raw_body in plan.get("projections_add", []):
        body = headed_pool_bodies.get(
            raw_body["qualification_segment_id"], raw_body)
        qualification_key = _segment_key_string(body)
        _qk = body["qualification_key"]
        store.insert_row("active_pool_segment_projection", {
            "projection_id": _uid("proj"),
            "environment_binding_digest": binding.binding_digest,
            "qualification_segment_id": body["qualification_segment_id"],
            "qualification_key": qualification_key,
            "stock_id": _qk["stock_id"],
            "domain_type": _qk["domain_type"],
            "domain_id": _qk["domain_id"],
            "path_id": _qk["path_id"],
            "identity_cycle_id": body["identity_cycle_id"],
            "scope_version_ref": body["scope_version_ref"],
            "entry_trade_date": body["entry_trade_date"],
            "segment_payload": body,
            "last_maintenance_ref": {
                "kind": "COMMAND",
                "command_id": draft["command_id"]},
            "projected_at": cmd_applied_at,
            "projection_digest": sha256_hex(canonical_encode(
                _tuplify(body))),
        })
    for segment in plan.get("projections_delete", []):
        # SS5.0.3 (fix round item 14): the delete is keyed by
        # (environment, qualification_key, active_segment_id) and
        # must hit EXACTLY one row; 0 or 2+ rows is a projection
        # drift and rolls the whole write set back BLOCKED.
        qualification_key = _segment_key_string(segment)
        with store._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'DELETE FROM {store._table("active_pool_segment_projection")} '
                    "WHERE environment_binding_digest = %s "
                    "AND qualification_key = %s "
                    "AND qualification_segment_id = %s",
                    (binding.binding_digest, qualification_key,
                     segment["qualification_segment_id"]))
                deleted = cursor.rowcount
        if deleted != 1:
            raise CmdContractError(
                f"SS5.0.3:projection delete for segment "
                f"{segment['qualification_segment_id']} hit "
                f"{deleted} rows, expected exactly 1; projection "
                "drift, whole write set rolls back")
    # SS7.2 produced sections, built from the post-write reduction.
    row54 = service._section54_for_draft(payload_fields)
    state_after = _reduce(store, binding.binding_digest)
    expectations = _parse_companion_expectations(
        payload_fields.get("companion_expectations"))
    carried_domains = {
        str(e[0]) for e in expectations if e[3] == "CARRIED_VERSION"}
    produced_domains = {
        str(e[0]) for e in expectations
        if e[3] == "PRODUCED_IN_TRANSACTION"}
    if carried_domains != set(row54.carried_companion_domains) or \
            produced_domains != set(row54.produced_snapshot_domains):
        raise Slice2Blocked(
            "COMPANION_EXPECTATION_SET_MISMATCH",
            "SS5.4/SS6.11.1:the draft companion_expectations "
            "CARRIED / PRODUCED domain sets must exactly equal the "
            "SS5.4 row sets; an undeclared or missing companion "
            "fails closed, never binds latest")
    pre_versions = {
        domain: _latest_snapshot_version(
            store, binding.binding_digest, domain)
        for domain in row54.produced_snapshot_domains}
    # Intermediate disclosure per produced envelope: states active
    # after this transaction whose affected scopes include the
    # domain (existing active minus released plus added).
    released_ids = {
        r["intermediate_state_id"]
        for r, _c in plan.get("intermediates_release", [])}
    active_after = [
        r for r in ctx["active_intermediates"]
        if r["intermediate_state_id"] not in released_ids]
    active_after += plan.get("intermediates_add", [])

    def _intermediate_refs_for(domain):
        refs = []
        for registration in active_after:
            scopes = registration.get("affected_consumer_scopes") or []
            if any(isinstance(s, dict) and s.get("domain") == domain
                   for s in scopes):
                refs.append(registration["intermediate_state_id"])
        return tuple(sorted(refs))

    # SS6.11.1 four-step order: (1) allocate this transaction's
    # produced versions deterministically, (2) fix every
    # EnvelopeCompanionRef (no counterpart digest, so no cycle),
    # (3) produce the envelopes with their refs inside, (4) write
    # the CompanionBindingRecords carrying the digests.
    planned_versions = {}
    for domain in row54.produced_snapshot_domains:
        existing_rows = store.fetch_rows(
            "snapshot_version_registry",
            {"environment_binding_digest": binding.binding_digest,
             "snapshot_domain": domain})
        planned_versions[domain] = \
            f"{domain}:v{len(existing_rows) + 1}"
    refs_by_domain = {}
    for exp in expectations:
        (e_domain, e_role, e_basis, e_kind, _tdk, _explicit,
         e_carried, _parent, e_mode) = exp
        e_domain = str(e_domain)
        if e_kind == "CARRIED_VERSION":
            carried_env_row = store.fetch_one(
                "formal_history_snapshot",
                {"environment_binding_digest": binding.binding_digest,
                 "snapshot_domain": e_domain,
                 "snapshot_version": e_carried})
            if carried_env_row is None:
                raise Slice2Blocked(
                    "COMPANION_CARRIED_VERSION_MISSING",
                    f"SS6.11.1:carried snapshot {e_domain} "
                    f"{e_carried} is missing")
            ref_trade_date = carried_env_row["snapshot"]["trade_date"]
            ref_version = e_carried
        else:
            ref_trade_date = applied_date
            ref_version = planned_versions[e_domain]
        ref = {"domain": e_domain, "role_in_joint_read": e_role,
               "basis": e_basis, "trade_date": ref_trade_date,
               "snapshot_version": ref_version,
               "temporal_binding_mode": e_mode}
        for produced_domain in row54.produced_snapshot_domains:
            if produced_domain != e_domain:
                refs_by_domain.setdefault(produced_domain, []).append(ref)
    produced = []
    for domain in row54.produced_snapshot_domains:
        section = _section_for_domain(
            state_after, domain, business_date,
            prev_trade_date=calendar_prev,
            as_of_date=_local_date8(cmd_applied_at))
        version, content_digest, _envelope = _produce_snapshot(
            store, binding, domain=domain, records=section["records"],
            section=section,
            trade_date=applied_date, ledger_as_of=cmd_applied_at,
            command_id=draft["command_id"],
            production_kind="COMMAND",
            companion_refs=refs_by_domain.get(domain, ()),
            active_intermediate_refs=_intermediate_refs_for(domain),
            authorization_refs=(approval["approval_id"],))
        if version != planned_versions[domain]:
            raise CmdContractError(
                "SS6.11.1:produced version diverged from the "
                "allocated version; whole write set rolls back")
        produced.append((domain, version, content_digest))
    produced_refs = [(d, v) for d, v, _dg in produced]
    snapshot_digests = {d: dg for d, _v, dg in produced}
    companion_bindings, _refs_again = _companion_bindings(
        store, binding, expectations=expectations, produced=produced,
        pre_versions=pre_versions, approval_id=approval["approval_id"],
        produced_trade_date=applied_date)
    if _refs_again != refs_by_domain:
        raise CmdContractError(
            "SS6.11.1:companion binding refs diverged from the "
            "envelope refs; whole write set rolls back")
    # SS7.5 in-transaction readback, three-way (fix round item 6):
    # recomputed digest == envelope content_digest == registry
    # content_digest; any divergence rolls the whole transaction
    # back.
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
        registry_row = store.fetch_one(
            "snapshot_version_registry",
            {"environment_binding_digest": binding.binding_digest,
             "snapshot_domain": domain, "snapshot_version": version})
        if registry_row is None:
            raise CmdContractError(
                f"SS7.5 readback: registry row {domain} {version} "
                "missing in-transaction")
        envelope = stored["snapshot"]
        recomputed = _envelope_digest(envelope)
        if recomputed != stored["content_digest"] or \
                recomputed != snapshot_digests[domain] or \
                registry_row.get("content_digest") != recomputed:
            raise CmdContractError(
                f"SS7.5 three-way readback: content digest "
                f"divergence for {domain} {version} (recomputed / "
                "envelope / registry); whole write set rolls back")
        checklist.append((domain, version, recomputed))
    checklist_digest = sha256_hex(canonical_encode(tuple(checklist)))
    # SS2.11.1 ApprovedEffectSnapshotItem (design L1102-1108; fix
    # round 2 group 2): the closed five-field set over the
    # EFFECTIVE_FORM bodies -- (effect_object_ref, object_kind,
    # spec_ordinal, typed_body, body_digest) with the effective
    # (post-lock-fill) body and its recomputed digest, never the
    # draft-stage subset.
    approved_snapshot = tuple(
        (effect, spec[0], spec[2],
         tuple(sorted(
             (k, _spec_norm(v)) for k, v in event[4].items())),
         sha256_hex(canonical_encode(tuple(sorted(
             (k, _spec_norm(v)) for k, v in event[4].items())))))
        for spec, effect, event in zip(
            lock_specs, effect_refs, plan_events))
    approved_snapshot_digest = sha256_hex(
        canonical_encode(approved_snapshot))
    # SS3.1 EstablishKeyBindingRecord + the CommandLedger spec set
    # with the EstablishTargetKey resolved to the bound real
    # ObjectKey (design L1090: after persistence every expected_key
    # is a real ObjectKey).  Non-ESTABLISH kinds keep the spec set
    # and the plan bindings unchanged.
    if kind == "ESTABLISH_MAINLINE":
        allocated_mainline_id = dict(
            plan.get("bindings") or ())["allocated_mainline_id"]
        establish_key_bindings = tuple(
            (spec[3], effect[3], draft["command_id"],
             allocated_mainline_id, cmd_applied_at)
            for spec, effect in zip(lock_specs, effect_refs))
        ledger_specs = tuple(
            (spec[0], spec[1], spec[2], effect[3], spec[4], spec[5],
             spec[6], spec[7])
            for spec, effect in zip(lock_specs, effect_refs))
    else:
        establish_key_bindings = tuple(plan.get("bindings") or ())
        ledger_specs = lock_specs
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
    # SS7.2 (fix round item 13): CMDManifest is inserted ONLY when
    # this transaction produced snapshot sections.
    manifest_id = None
    if produced_refs:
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
        "establish_key_bindings": establish_key_bindings,
        "execution_idempotency_key": key,
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": executor["principal_kind"],
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "expected_effect_keys": tuple(
            key_ for _k, _d, _o, key_ in effect_refs),
        "expected_effect_specs": ledger_specs,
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
    # AC-06 (fix round 2 group 4): the independent readback
    # expectation -- the full-reduction preview digest at this
    # command's watermark, computed from the just-committed rows
    # and stored in the receipt; the post-commit readback
    # recomputes it from persisted rows and must match exactly.
    full_preview_digest = _full_reduction_preview_digest(
        store, binding.binding_digest, cmd_applied_at)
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
        "establish_key_bindings": establish_key_bindings,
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
            "reduction_preview_digest": full_preview_digest,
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
        "reduction_preview_digest": full_preview_digest,
    }


# ---------------------------------------------------------------------------
# Initialization baselines (SS2.14 / SS6.1) -- isolated construction
# form only.  Formal-environment initialization stays BLOCKED and is
# not reachable from this module.
# ---------------------------------------------------------------------------


def source_asset_content_digest(source_ref, identities) -> str:
    """Content digest of a source asset's historical-identity
    enumeration (fix round 3 item 4): the digest a baseline spec
    binds in source_digests for the asset named source_ref.  The
    registrar recomputes it from the enumeration the port
    resolves, so a caller's claimed digest is verified against
    the asset content, never trusted."""
    normalized = tuple(sorted(
        ((ident["mainline_id"], ident["identity_cycle_id"],
          ident.get("identity_status"),
          tuple(ident.get("canonical_member_root_ids") or ()))
         for ident in identities),
        key=lambda item: (item[0], item[1])))
    return sha256_hex(canonical_encode(
        ("SourceAssetEnumeration", source_ref, normalized)))


def _scope_asset_member_ids(asset, field):
    """Round-13 fix batch 8 (7886550728 item 3): a Scope
    source asset's member id fields are lists of strings or
    absent.  A scalar (e.g. 123) died as a bare TypeError
    inside sorted(); a string (e.g. "r1") was silently split
    into characters and impersonated a two-member set.  Both
    shapes now fail with the UNREADABLE code family BEFORE
    any digest or set comparison reads them."""
    value = asset.get(field)
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)) or \
            any(type(v) is not str for v in value):
        raise CmdContractError(
            "SCOPE_SOURCE_ASSET_UNREADABLE:SS2.6.2:scope "
            f"source asset {field} must be a list of member "
            f"id strings or absent, got {value!r}")
    return tuple(sorted(value))


def scope_asset_content_digest(asset) -> str:
    """Content digest of a fixed Scope source asset (SS2.6.2;
    Codex round-2 R2-04, round-13 fix batch 7), in the same
    canonical-encode discipline as source_asset_content_digest
    above: the digest binds the asset ref, the fixed version,
    the member Root / stock sets, the Root-member mapping ref
    and the as-of / cutoff pair.  Planners and the baseline
    registrar recompute it from the asset the fixed-asset port
    resolves, so a draft's claimed source_digest is verified
    against the asset content, never trusted."""
    return sha256_hex(canonical_encode((
        "ScopeSourceAsset",
        asset["asset_ref"], asset["version_ref"],
        _scope_asset_member_ids(asset, "member_root_ids"),
        _scope_asset_member_ids(asset, "member_stock_ids"),
        asset.get("root_member_mapping_ref"),
        asset.get("source_as_of"),
        asset.get("source_cutoff_at"))))


def fade_candidate_content_digest(asset) -> str:
    """Content digest of a fixed M09 fade-candidate asset
    (SS2.7.1; Codex round-2 R2-04, round-13 fix batch 7): binds
    the asset ref, the fixed version, the entry kind, the
    target mainline and parent versions, and the four handover
    guard values (direct_candidate_eligible,
    required_next_step, formal_fade_confirmed,
    live_exit_applied) -- a candidate whose guard values change
    is a different asset content and its digest moves."""
    return sha256_hex(canonical_encode((
        "FadeCandidateAsset",
        asset["asset_ref"], asset["version_ref"],
        asset.get("entry_kind"), asset.get("mainline_id"),
        asset.get("live_snapshot_version"),
        asset.get("scope_version"),
        asset.get("direct_candidate_eligible"),
        asset.get("required_next_step"),
        asset.get("formal_fade_confirmed"),
        asset.get("live_exit_applied"))))


def _record_fact_key(domain, record):
    """The SourceFactBody (object_kind, domain, object_key,
    object_id) a baseline record must be attested by."""
    kind = record.get("record_kind")
    if kind == "REGISTRY_RECORD":
        return (kind, domain, (record["mainline_id"],),
                record["mainline_id"])
    if kind == "SCOPE_RECORD":
        return (kind, domain, (record["mainline_id"],),
                record["scope_version"])
    if kind == "ROLE_TENURE":
        return (kind, domain,
                (record["mainline_id"], record["identity_cycle_id"],
                 record["role_type"]),
                record["role_record_id"])
    if kind == "POOL_QUALIFICATION_RECORD":
        return (kind, domain, _segment_key(record),
                record["qualification_segment_id"])
    if kind == "FADE_CONFIRMATION_EVENT":
        return (kind, domain,
                (record["mainline_id"], record["identity_cycle_id"]),
                record["fade_event_id"])
    if kind == "LIVE_EXIT_EVENT":
        return (kind, domain,
                (record["mainline_id"], record["identity_cycle_id"]),
                record["live_exit_event_id"])
    if kind == "MAINLINE_ANNOTATION":
        return (kind, domain,
                (record["mainline_id"], record["identity_cycle_id"]),
                record["annotation_id"])
    raise CmdContractError(
        f"SS2.14:no SourceFactBody key derivation for record_kind "
        f"{kind!r} in {domain}; fail-closed")


def _validate_source_facts(domain, spec):
    """SS2.14 SourceFactBody pairing for one baseline domain
    (design L1583; fix round 3 item 5).  For CONSTRUCTED_RECORDS
    the source_fact_bodies must pair with the baseline records
    as a multiset on (object_kind, domain, object_key,
    object_id, full typed_body): two records of one mainline in
    different identity cycles share a fact key, so key-only
    pairing folds them and lets one record go unattested.
    Every body_digest must recompute from its typed_body.  For
    every other baseline kind the facts must be empty."""
    facts = spec.get("source_fact_bodies") or []
    if spec.get("kind") != "CONSTRUCTED_RECORDS":
        if facts:
            raise CmdContractError(
                f"SS2.14:{domain} source_fact_bodies must be "
                "empty unless the baseline kind is "
                "CONSTRUCTED_RECORDS")
        return
    expected = []
    for record in spec.get("records") or []:
        expected.append((
            _record_fact_key(domain, record),
            canonical_encode(_spec_norm(_payload_mapping(
                strip_record_header(record))))))
    seen = []
    for fact in facts:
        fact_key = (fact["object_kind"], fact["domain"],
                    tuple(fact["object_key"]), fact["object_id"])
        fact_body = _payload_mapping(fact["typed_body"])
        recomputed = sha256_hex(canonical_encode(tuple(
            sorted((k, _spec_norm(v))
                   for k, v in fact_body.items()))))
        if fact["body_digest"] != recomputed:
            raise CmdContractError(
                f"SS2.14:{domain} SourceFactBody {fact_key} "
                "body_digest does not recompute from its "
                "typed_body")
        seen.append((fact_key, canonical_encode(
            _spec_norm(fact_body))))
    if sorted(seen) != sorted(expected):
        raise CmdContractError(
            f"SS2.14:{domain} source_fact_bodies must pair 1:1 "
            "with the baseline records on (object_kind, "
            "object_key, object_id, typed_body); facts="
            f"{sorted(k for k, _b in seen)} records="
            f"{sorted(k for k, _b in expected)}")


# SS2.14 record/domain correspondence (fix round 4 item 2): the
# record kinds a baseline of each formal domain may carry.
# FORMAL_FADE_CMD / FORMAL_ANNOTATION carried no CONSTRUCTED
# baseline records through round 13 fix batch 6 -- their
# constructed record shape was a registered follow-up, so the
# two domains could not carry a baseline at all.  Codex
# round-2 R2-02 (round-13 fix batch 7) requires the carrying
# capacity AND the SS2.14 reduction seeding in the same batch
# (carrying without seeding would make duplicate creation
# immediately reachable): the fade domain carries
# FADE_CONFIRMATION_EVENT and LIVE_EXIT_EVENT bodies, the
# annotation domain carries MAINLINE_ANNOTATION bodies, each
# with the closed key sets of _BASELINE_BODY_KEYS below.
_DOMAIN_RECORD_KINDS = {
    "REGISTRY_LIVE_IDENTITY": frozenset({"REGISTRY_RECORD"}),
    "LIVE_SCOPE": frozenset({"SCOPE_RECORD"}),
    "SAME_DAY_ROLE_AS_OF_T": frozenset({"ROLE_TENURE"}),
    "PRIOR_ROLE_T_MINUS_1": frozenset({"ROLE_TENURE"}),
    "ACTIVE_POOL_T_MINUS_1": frozenset(
        {"POOL_QUALIFICATION_RECORD"}),
    "FORMAL_FADE_CMD": frozenset(
        {"FADE_CONFIRMATION_EVENT", "LIVE_EXIT_EVENT"}),
    "FORMAL_ANNOTATION": frozenset({"MAINLINE_ANNOTATION"}),
}


def _record_shape_key(domain, record):
    """The registration identity key of one baseline record
    within its domain (fix round 4 item 2).  Fix round 5
    residual R3: key components must be present and hashable --
    a missing component (a Tenure whose role_record_id is None)
    or an unhashable one (a list in place of an id) raises
    CmdContractError here, never a bare TypeError from a set /
    dict operation downstream."""
    if not isinstance(record, dict):
        raise CmdContractError(
            f"SS2.14:{domain} baseline record is not a mapping: "
            f"{type(record).__name__}; fail-closed")
    kind = record.get("record_kind")
    if kind == "REGISTRY_RECORD":
        key = (record.get("mainline_id"),
               record.get("identity_cycle_id"))
    elif kind == "SCOPE_RECORD":
        key = (record.get("mainline_id"),
               record.get("identity_cycle_id"),
               record.get("scope_version"))
    elif kind == "ROLE_TENURE":
        key = (record.get("role_record_id"),)
    elif kind == "POOL_QUALIFICATION_RECORD":
        key = (record.get("qualification_segment_id"),)
    elif kind == "FADE_CONFIRMATION_EVENT":
        key = (record.get("fade_event_id"),)
    elif kind == "LIVE_EXIT_EVENT":
        key = (record.get("live_exit_event_id"),)
    elif kind == "MAINLINE_ANNOTATION":
        key = (record.get("annotation_id"),)
    else:
        raise CmdContractError(
            f"SS2.14:no registration key derivation for "
            f"record_kind {kind!r} in {domain}; fail-closed")
    if any(component is None for component in key):
        raise CmdContractError(
            f"SS2.14:{domain} baseline record of kind {kind} "
            f"carries a None registration-key component {key}; "
            "a record without a full identity key is refused")
    try:
        hash(key)
    except TypeError:
        raise CmdContractError(
            f"SS2.14:{domain} baseline record of kind {kind} "
            f"carries an unhashable registration-key component "
            f"{key}; fail-closed") from None
    return key


# SS2.5.1 / SS2.6.1 / SS2.9 / SS2.10.2 design business key sets
# of the record kinds a baseline may carry (fix round 5 item
# 1.5): a baseline record's key set must equal the design set
# union {record_kind} EXACTLY -- a missing design field and a
# surplus legacy field (member_root_ids / business_effective_
# date on a Registry body, flat key fields on a pool body) are
# both refused at registration, which is the runtime closed-set
# rejection surface for baseline records.
_BASELINE_BODY_KEYS = {
    "REGISTRY_RECORD": frozenset({
        "mainline_id", "canonical_subject_key",
        "identity_cycle_id", "identity_status", "is_live",
        "valid_from", "valid_to", "current_scope_version"}),
    "SCOPE_RECORD": frozenset({
        "mainline_id", "identity_cycle_id", "scope_version",
        "member_root_ids", "member_stock_ids",
        "scope_members_verified", "member_overrides",
        "source_asset_ref", "source_version_ref",
        "source_digest", "source_as_of", "source_cutoff_at",
        "root_member_mapping_ref", "valid_from", "valid_to"}),
    "ROLE_TENURE": frozenset({
        "role_record_id", "mainline_id", "identity_cycle_id",
        "role_type", "stock_id", "valid_from", "valid_to",
        "effective_from", "revoked_or_replaced_trade_date",
        "revoked_cmd_applied_at", "ended_trade_date",
        "ended_cmd_applied_at"}),
    "POOL_QUALIFICATION_RECORD": frozenset({
        "qualification_segment_id",
        "previous_qualification_segment_id", "qualification_key",
        "entry_trade_date", "admitted_trade_date",
        "origin_attribution", "related_observation_ref",
        "scope_version_ref", "identity_cycle_id",
        "registry_identity_ref", "is_effective"}),
    # Codex round-2 R2-02 (round-13 fix batch 7): the fade /
    # annotation baseline bodies, in the exact field form the
    # SS2.7.1 / SS2.7.2 / SS2.8.1 planners produce (the
    # record-header fields are the pending Owner-ruling item
    # of R2-01 and are NOT part of these sets today).
    "FADE_CONFIRMATION_EVENT": frozenset({
        "fade_event_id", "mainline_id", "identity_cycle_id",
        "business_effective_date", "candidate_asset_ref",
        "candidate_version_ref", "candidate_digest",
        "candidate_live_snapshot_version",
        "candidate_scope_version", "evidence_refs"}),
    "LIVE_EXIT_EVENT": frozenset({
        "live_exit_event_id", "mainline_id",
        "identity_cycle_id", "business_effective_date",
        "exit_basis_kind", "related_fade_event_ref",
        "evidence_refs"}),
    "MAINLINE_ANNOTATION": frozenset({
        "annotation_id", "mainline_id", "identity_cycle_id",
        "annotation_kind", "business_effective_date",
        "evidence_refs", "proposal_ref", "proposal_digest"}),
}

# SS2.3.4 closed body key sets for every record kind a
# snapshot section may carry (Codex round-2 R2-01 item 2;
# round-13 fix batch 7): the seven baseline-carried kinds take
# the _BASELINE_BODY_KEYS sets verbatim (one source of truth),
# and ROLE_CHANGE_EVENT -- produced only by the ledger leg --
# takes the field form the SS2.9 planners produce.  The
# record-header fields are NOT part of these sets today (the
# pending Owner-ruling item of R2-01).
_SECTION_RECORD_BODY_KEYS = {
    **_BASELINE_BODY_KEYS,
    "ROLE_CHANGE_EVENT": frozenset({
        "role_change_event_id", "change_kind", "mainline_id",
        "identity_cycle_id", "role_type", "old_stock_id",
        "new_stock_id", "old_role_record_id",
        "new_role_record_id", "business_effective_date",
        "valid_from", "valid_to",
        "revoked_or_replaced_trade_date",
        "revoked_cmd_applied_at", "ended_trade_date",
        "ended_cmd_applied_at", "evidence_refs"}),
}

_QUALIFICATION_KEY_FIELDS = frozenset({
    "stock_id", "domain_type", "domain_id", "path_id"})

_MAINLINE_PATH_IDS = frozenset({
    "PATH_GENE", "PATH_STRONG_TREND", "PATH_ZHONGJUN"})


def _require_nonblank_str(record, field, *, domain, kind):
    value = record.get(field)
    if type(value) is not str or not value.strip():
        raise CmdContractError(
            f"SS2.14:{domain} baseline {kind} field {field} "
            "must be a non-blank string")
    return value


def _require_evidence_refs(record, *, domain, kind):
    """The evidence_refs list form shared by the fade / exit /
    annotation baseline bodies (Codex round-2 R2-02 carrying,
    round-13 fix batch 7): a list (possibly empty) of non-blank
    strings -- the same form the command planners emit."""
    refs = record.get("evidence_refs")
    if not isinstance(refs, list) or any(
            type(ref) is not str or not ref.strip()
            for ref in refs):
        raise CmdContractError(
            f"SS2.14:{domain} baseline {kind} evidence_refs "
            "must be a list of non-blank strings")


def _validate_baseline_body_values(domain, kind, record, *,
                                   business_date=None):
    """Per-field value guards for one baseline record whose
    key set already matched the design closed set (fix round 5
    items 1.2 / 1.4 / 1.5): the Registry valid_from / valid_to
    rules, the Scope source six fields guarded field by field,
    and the QualificationKey internal four-field closed set
    with the SS2.10.1 domain bindings copied dead (no else
    fall-through)."""
    if kind == "REGISTRY_RECORD":
        _require_nonblank_str(
            record, "canonical_subject_key", domain=domain,
            kind=kind)
        _require_nonblank_str(
            record, "valid_from", domain=domain, kind=kind)
        # Codex round-2 R2-03 (round-13 fix batch 7): the
        # Registry valid_from is a STRICT ISO calendar date --
        # the round-5 non-blank-only form let "not-a-date"
        # ride lexicographic comparisons into a VERIFIED
        # envelope.  The date guards live at this entrance and
        # do not wait for the G10 read gate.
        if _iso_date_or_none(record.get("valid_from")) is None:
            raise CmdContractError(
                "SS2.5.1:REGISTRY baseline record valid_from "
                "must be a strict ISO calendar date; a non-date "
                "value must never ride a lexicographic "
                "comparison into a VERIFIED envelope "
                "(Codex round-2 R2-03)")
        if record.get("identity_status") not in (
                "confirmed", "void_duplicate", None):
            raise CmdContractError(
                "SS2.14:REGISTRY baseline record identity_status "
                "outside the closed set {confirmed, "
                "void_duplicate, None}")
        if record["is_live"]:
            if record.get("valid_to") is not None:
                raise CmdContractError(
                    "SS2.5.1:a Live baseline REGISTRY record "
                    "must carry valid_to None")
            _require_nonblank_str(
                record, "current_scope_version", domain=domain,
                kind=kind)
        else:
            _require_nonblank_str(
                record, "valid_to", domain=domain, kind=kind)
            # Codex round-2 R2-03: the non-Live valid_to is a
            # strict ISO calendar date too, and the lifecycle
            # relation valid_from <= valid_to must hold -- both
            # operands are strict ISO dates at this point, so
            # the string comparison IS a date comparison.
            if _iso_date_or_none(record.get("valid_to")) is None:
                raise CmdContractError(
                    "SS2.5.1:a non-Live REGISTRY baseline "
                    "record valid_to must be a strict ISO "
                    "calendar date (Codex round-2 R2-03)")
            if record["valid_from"] > record["valid_to"]:
                raise CmdContractError(
                    "SS2.5.1:a non-Live REGISTRY baseline "
                    "record must satisfy valid_from <= "
                    "valid_to (Codex round-2 R2-03)")
            if record.get("current_scope_version") is not None:
                raise CmdContractError(
                    "SS2.5.1:a non-Live baseline REGISTRY record "
                    "must carry current_scope_version None")
    elif kind == "SCOPE_RECORD":
        _require_nonblank_str(
            record, "source_asset_ref", domain=domain, kind=kind)
        version_ref = _require_nonblank_str(
            record, "source_version_ref", domain=domain,
            kind=kind)
        if version_ref.strip().lower() == "latest":
            raise CmdContractError(
                "SS2.6.1:baseline SCOPE source_version_ref "
                "must be a fixed version; 'latest' is forbidden")
        digest = _require_nonblank_str(
            record, "source_digest", domain=domain, kind=kind)
        if len(digest) != 64 or any(
                c not in "0123456789abcdefABCDEF" for c in digest):
            raise CmdContractError(
                "SS2.6.1:baseline SCOPE source_digest must be "
                "a 64-hex SHA-256 digest")
        _require_nonblank_str(
            record, "root_member_mapping_ref", domain=domain,
            kind=kind)
        as_of = _baseline_moment(
            record.get("source_as_of"), domain, "source_as_of")
        cutoff = _baseline_moment(
            record.get("source_cutoff_at"), domain,
            "source_cutoff_at")
        if as_of > cutoff:
            raise CmdContractError(
                "SS2.6.1:baseline SCOPE source_as_of must be "
                "<= source_cutoff_at")
        _require_nonblank_str(
            record, "valid_from", domain=domain, kind=kind)
        # Codex round-2 R2-03 + RH-REG-02 Option B (Tony 2026-12-25):
        # baseline Scope valid_from is a strict ISO calendar date.
        # When an explicit approved business date (the legacy
        # original's issuance / approved business date) is supplied
        # via business_date, valid_from must equal it.  During
        # single-watermark initialization, trade_date is NOT the
        # legacy Scope's original date; valid_from <= local_date_utc8(
        # ledger_as_of) is enforced fail-closed at the G10 write gate.
        if _iso_date_or_none(record.get("valid_from")) is None:
            raise CmdContractError(
                "SS2.6.1:baseline SCOPE valid_from must be a "
                "strict ISO calendar date (Codex round-2 "
                "R2-03)")
        if business_date is not None and \
                record.get("valid_from") != business_date:
            raise CmdContractError(
                "SS2.6.1:baseline SCOPE valid_from "
                f"{record.get('valid_from')!r} must equal the "
                f"approved business date {business_date!r}; a "
                "Scope effective from another day fails the "
                "initialization closed (Codex round-2 R2-03)")
        if record.get("valid_to") is not None:
            raise CmdContractError(
                "SS2.6.1:a baseline SCOPE record is a current "
                "effective Scope and must carry valid_to None")
        for field in ("member_root_ids", "member_stock_ids"):
            members = record.get(field)
            # Fix round 7 group 4 (same entrance, baseline
            # side): a member id carrying the "|" key
            # separator is refused here too, so a tampered
            # persisted baseline Scope cannot smuggle a
            # separator-carrying member past the payload
            # entrance the planning refusal guards.
            if not isinstance(members, (list, tuple)) or \
                    not members or any(
                        type(m) is not str or not m or "|" in m
                        for m in members) or \
                    tuple(sorted(set(members))) != tuple(members):
                raise CmdContractError(
                    f"SS2.6.1:baseline SCOPE {field} must be a "
                    "non-empty sorted-unique string set free "
                    "of the '|' separator")
        if record.get("scope_members_verified") is not True:
            raise CmdContractError(
                "SS2.6.1:baseline SCOPE scope_members_verified "
                "must be exactly True")
        if record.get("member_overrides") not in ([], ()):
            raise CmdContractError(
                "SS2.6.1:baseline SCOPE member_overrides must "
                "be empty in the first period")
    elif kind == "ROLE_TENURE":
        # Round-13 residual fix batch 4 (observation O4):
        # baseline tenure bodies get their per-field value
        # guards too -- valid_from must be a strict ISO date
        # (the sections compare it against trade dates; a
        # malformed value must never ride a lexicographic
        # comparison), and the end fields carry the shared
        # in-presence shape discipline.
        if _iso_date_or_none(record.get("valid_from")) is None:
            raise CmdContractError(
                "SS2.10.2:baseline ROLE_TENURE valid_from "
                "must be a strict ISO date")
        _validate_tenure_end_shapes(record)
    elif kind == "POOL_QUALIFICATION_RECORD":
        qkey = record.get("qualification_key")
        if not isinstance(qkey, dict) or \
                set(qkey) != _QUALIFICATION_KEY_FIELDS:
            raise CmdContractError(
                "SS2.10.1:baseline POOL qualification_key must "
                "be a mapping with exactly the four fields "
                "{stock_id, domain_type, domain_id, path_id}; "
                "the flat four-field body shape is refused")
        for field in _QUALIFICATION_KEY_FIELDS:
            value = qkey[field]
            if type(value) is not str or not value.strip():
                raise CmdContractError(
                    f"SS2.10.1:qualification_key.{field} must "
                    "be a non-blank string")
        domain_type = qkey["domain_type"]
        if domain_type == "MAINLINE":
            if qkey["domain_id"] == "INDEPENDENT_TWO_BOARD":
                raise CmdContractError(
                    "SS2.10.1:a MAINLINE qualification domain_id "
                    "must be a mainline_id, never the "
                    "INDEPENDENT_TWO_BOARD literal")
            if qkey["path_id"] not in _MAINLINE_PATH_IDS:
                raise CmdContractError(
                    "SS2.10.1:a MAINLINE qualification path_id "
                    f"must be one of {sorted(_MAINLINE_PATH_IDS)}")
        elif domain_type == "INDEPENDENT_TWO_BOARD":
            if qkey["domain_id"] != "INDEPENDENT_TWO_BOARD" or \
                    qkey["path_id"] != "PATH_INDEPENDENT_TWO_BOARD":
                raise CmdContractError(
                    "SS2.10.1:an INDEPENDENT_TWO_BOARD "
                    "qualification must carry domain_id "
                    "INDEPENDENT_TWO_BOARD and path_id "
                    "PATH_INDEPENDENT_TWO_BOARD")
        else:
            raise CmdContractError(
                "SS2.10.1:qualification domain_type outside "
                f"the closed set: {domain_type!r}")
        # Round-13 fix batch 11 (Codex audit round 3, the one
        # Blocker B3-01; Mira #15 comments 7901127969 +
        # 7901158573): the segment's own date and required-field
        # semantics (SS2.10.2).  Through batch 10 this branch
        # read only the qualification_key and is_effective: a
        # baseline segment whose entry_trade_date was not a
        # date at all, equal to / after the initialization
        # trade_date, whose admitted date differed from its
        # entry date, whose origin was blank, or whose
        # domain-fractal companion refs were inverted still
        # registered and projected VERIFIED_PRESENT -- a
        # forged present segment built from an unguarded
        # baseline body.  The guards below close the record
        # itself, field by field against SS2.10.2.  The codes
        # are SELF-CHOSEN (the frozen text carries no literal
        # for them) and are registered in
        # docs/cmd-slice2-section13-3-registry.md.
        segment_id = record.get("qualification_segment_id")
        if type(segment_id) is not str or not segment_id.strip():
            raise CmdContractError(
                "BASELINE_POOL_SEGMENT_ID_BLANK:SS2.10.2:"
                "a baseline POOL qualification_segment_id "
                "must be a non-blank string (the segment's "
                "global identity); the initialization fails "
                "closed (Codex round-3 B3-01)")
        previous_id = record.get(
            "previous_qualification_segment_id")
        if previous_id is not None and (
                type(previous_id) is not str
                or not previous_id.strip()):
            raise CmdContractError(
                "BASELINE_POOL_PREVIOUS_SEGMENT_ID_INVALID:"
                "SS2.10.2:a baseline POOL "
                "previous_qualification_segment_id must be "
                "None (first admission) or a non-blank fixed "
                "segment id; the initialization fails closed "
                "(Codex round-3 B3-01)")
        entry = _iso_date_or_none(record.get("entry_trade_date"))
        if entry is None:
            raise CmdContractError(
                "BASELINE_POOL_ENTRY_DATE_INVALID:SS2.10.2:"
                "a baseline POOL entry_trade_date must be a "
                "strict ISO calendar date (non-blank string, "
                "round-trip form); a non-date value must "
                "never ride a lexicographic comparison into "
                "a VERIFIED envelope (Codex round-3 B3-01)")
        if _iso_date_or_none(business_date) is None:
            raise CmdContractError(
                "BASELINE_POOL_BUSINESS_DATE_MISSING:"
                "SS2.10.2:the entry-date order check needs "
                "the initialization trade_date; an absent or "
                "non-ISO business_date fails closed rather "
                "than skipping the T-1 order check (Codex "
                "round-3 B3-01)")
        if not entry < business_date:
            raise CmdContractError(
                "BASELINE_POOL_ENTRY_DATE_NOT_BEFORE_TRADE_DATE:"
                "SS2.10.2:a baseline POOL entry_trade_date "
                f"{entry!r} must be strictly before the "
                f"initialization trade_date {business_date!r} "
                "(the segment lives in the T-1 section); the "
                "initialization fails closed (Codex round-3 "
                "B3-01)")
        admitted = _iso_date_or_none(
            record.get("admitted_trade_date"))
        if admitted is None:
            raise CmdContractError(
                "BASELINE_POOL_ADMITTED_DATE_INVALID:"
                "SS2.10.2:a baseline POOL admitted_trade_date "
                "must be a strict ISO calendar date "
                "(non-blank string, round-trip form) "
                "(Codex round-3 B3-01)")
        if admitted != entry:
            raise CmdContractError(
                "BASELINE_POOL_ADMITTED_DATE_MISMATCH:"
                "SS2.10.2:a baseline POOL admitted_trade_date "
                f"{admitted!r} must equal its entry_trade_date "
                f"{entry!r} exactly (Codex round-3 B3-01)")
        origin = record.get("origin_attribution")
        if type(origin) is not str or not origin.strip():
            raise CmdContractError(
                "BASELINE_POOL_ORIGIN_ATTRIBUTION_BLANK:"
                "SS2.10.2:a baseline POOL origin_attribution "
                "must be a non-blank string (the fixed "
                "original attribution evidence ref); the "
                "initialization fails closed (Codex round-3 "
                "B3-01)")
        # SS2.10.2 domain fractal for the four companion
        # refs: MAINLINE carries the companion triple
        # (scope / cycle / registry) and no observation ref;
        # INDEPENDENT_TWO_BOARD carries the observation ref
        # and none of the companion triple.  Presence and
        # shape only -- the cross-domain pairing guard
        # (_validate_baseline_cross_domain_pairing) keeps
        # owning the pairing semantics; nothing here loosens
        # it.
        related = record.get("related_observation_ref")
        if domain_type == "MAINLINE":
            if related is not None:
                raise CmdContractError(
                    "BASELINE_POOL_OBSERVATION_REF_FRACTAL:"
                    "SS2.10.2:a MAINLINE baseline POOL record "
                    "must carry related_observation_ref None "
                    "(the observation ref belongs to "
                    "INDEPENDENT_TWO_BOARD); the "
                    "initialization fails closed (Codex "
                    "round-3 B3-01)")
            for field in ("scope_version_ref",
                          "identity_cycle_id",
                          "registry_identity_ref"):
                value = record.get(field)
                if type(value) is not str or not value.strip():
                    raise CmdContractError(
                        "BASELINE_POOL_COMPANION_REF_FRACTAL:"
                        "SS2.10.2:a MAINLINE baseline POOL "
                        f"record must carry {field} as a "
                        "non-blank string (companion ref); "
                        "the initialization fails closed "
                        "(Codex round-3 B3-01)")
        else:  # INDEPENDENT_TWO_BOARD
            if type(related) is not str or not related.strip():
                raise CmdContractError(
                    "BASELINE_POOL_OBSERVATION_REF_FRACTAL:"
                    "SS2.10.2:an INDEPENDENT_TWO_BOARD "
                    "baseline POOL record must carry "
                    "related_observation_ref as a non-blank "
                    "string (the fixed RW observation ref); "
                    "the initialization fails closed (Codex "
                    "round-3 B3-01)")
            for field in ("scope_version_ref",
                          "identity_cycle_id",
                          "registry_identity_ref"):
                if record.get(field) is not None:
                    raise CmdContractError(
                        "BASELINE_POOL_COMPANION_REF_FRACTAL:"
                        "SS2.10.2:an INDEPENDENT_TWO_BOARD "
                        f"baseline POOL record must carry "
                        f"{field} None; the initialization "
                        "fails closed (Codex round-3 B3-01)")
        # Fix round 6 item 8 (choice: registration-time True
        # requirement, stated here per the review's either/or):
        # a baseline ACTIVE_POOL record must be effective.  The
        # round-5 shape accepted is_effective False and still
        # projected the record and treated it as an active
        # segment in duplicate-key / exit / EXIT_LIVE handling.
        # Rather than filtering at every downstream read, the
        # registrar refuses a non-effective baseline segment
        # outright -- every segment in the reduced state is
        # effective by construction (the command planners only
        # ever write is_effective True).
        if record.get("is_effective") is not True:
            raise CmdContractError(
                "SS2.10.1:baseline POOL record is_effective "
                "must be exactly True; a non-effective segment "
                "is refused at registration, never projected "
                "as active")
    elif kind == "FADE_CONFIRMATION_EVENT":
        # Codex round-2 R2-02 carrying (round-13 fix batch 7):
        # the fade baseline body guards mirror the SS2.7.1
        # planner's own value rules (fixed version, never
        # implicit; 64-hex candidate digest; strict business
        # date), so a registered baseline fade is a body the
        # command leg itself could have produced.
        for field in ("fade_event_id", "mainline_id",
                      "identity_cycle_id", "candidate_asset_ref",
                      "candidate_version_ref",
                      "candidate_live_snapshot_version",
                      "candidate_scope_version"):
            _require_nonblank_str(
                record, field, domain=domain, kind=kind)
        if _is_implicit_ref(record.get("candidate_version_ref")):
            raise CmdContractError(
                "SS2.7.1:a baseline FADE candidate_version_ref "
                "must be a fixed version, never an implicit "
                "reference (SS2.2.1)")
        digest = record.get("candidate_digest")
        if type(digest) is not str or len(digest) != 64 or \
                any(ch not in "0123456789abcdef"
                    for ch in digest):
            raise CmdContractError(
                "SS2.7.1:a baseline FADE candidate_digest must "
                "be 64 lowercase hex characters")
        if _iso_date_or_none(
                record.get("business_effective_date")) is None:
            raise CmdContractError(
                "SS2.7.1:a baseline FADE "
                "business_effective_date must be a strict ISO "
                "calendar date")
        _require_evidence_refs(record, domain=domain, kind=kind)
    elif kind == "LIVE_EXIT_EVENT":
        for field in ("live_exit_event_id", "mainline_id",
                      "identity_cycle_id"):
            _require_nonblank_str(
                record, field, domain=domain, kind=kind)
        if record.get("exit_basis_kind") not in (
                "CONFIRMED_FORMAL_FADE",
                "OWNER_APPROVED_NON_FADE", "REVOKE_MAINLINE",
                "DELIST_MAINLINE"):
            raise CmdContractError(
                "SS2.7.2:a baseline LIVE_EXIT exit_basis_kind "
                "is outside the closed four-value set")
        if _iso_date_or_none(
                record.get("business_effective_date")) is None:
            raise CmdContractError(
                "SS2.7.2:a baseline LIVE_EXIT "
                "business_effective_date must be a strict ISO "
                "calendar date")
        related = record.get("related_fade_event_ref")
        if related is not None and (
                type(related) is not str or not related.strip()):
            raise CmdContractError(
                "SS2.7.2:a baseline LIVE_EXIT "
                "related_fade_event_ref must be None or a "
                "non-blank string")
        _require_evidence_refs(record, domain=domain, kind=kind)
    elif kind == "MAINLINE_ANNOTATION":
        for field in ("annotation_id", "mainline_id",
                      "identity_cycle_id", "proposal_ref"):
            _require_nonblank_str(
                record, field, domain=domain, kind=kind)
        if record.get("annotation_kind") != "OBSERVATION":
            raise CmdContractError(
                "SS2.8.1:a baseline ANNOTATION annotation_kind "
                "allows OBSERVATION only in the first period")
        if _iso_date_or_none(
                record.get("business_effective_date")) is None:
            raise CmdContractError(
                "SS2.8.1:a baseline ANNOTATION "
                "business_effective_date must be a strict ISO "
                "calendar date")
        digest = record.get("proposal_digest")
        if type(digest) is not str or len(digest) != 64 or \
                any(ch not in "0123456789abcdef"
                    for ch in digest):
            raise CmdContractError(
                "SS2.8.1:a baseline ANNOTATION proposal_digest "
                "must be 64 lowercase hex characters")
        _require_evidence_refs(record, domain=domain, kind=kind)


def _baseline_moment(value, domain, field):
    # Fix round 6 item 6: the same aware rule as _aware_moment
    # (tzinfo present AND utcoffset() not None), two-place
    # change kept in lockstep.
    moment = value
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(
                value.replace("Z", "+00:00"))
        except ValueError:
            moment = None
    if not isinstance(moment, datetime) or moment.tzinfo is None \
            or moment.utcoffset() is None:
        raise CmdContractError(
            f"SS2.6.1:{domain} baseline SCOPE {field} must be "
            "an aware ISO-8601 datetime")
    return moment


def _validate_baseline_record_shapes(domain, spec, *,
                                     business_date=None,
                                     ledger_as_of_date=None):
    """SS2.14 registration-time record shape checks (fix round
    4 item 2).  The round-3 validators keyed several structures
    through folding maps (records_by_key, the reduction's
    per-mainline buckets), so malformed record SETS passed
    silently: two Live records of one mainline folded to one
    (the UB-17 Root-set check never saw the second), an
    is_live=None ghost record paired with nothing yet still
    seeded the reduction, duplicate record keys overwrote each
    other (registry by mainline+cycle, pool by segment_id), and
    a record_kind could sit in the wrong domain.  The registrar
    now refuses, per domain: a record_kind outside the domain's
    correspondence set; a duplicate record key; (REGISTRY) an
    is_live that is not a bool, and more than one Live record
    per mainline; and duplicate source_asset_refs."""
    records = list(spec.get("records") or [])
    allowed = _DOMAIN_RECORD_KINDS[domain]
    seen_keys = {}
    seen_qkeys = {}
    live_mainlines = set()
    for record in records:
        if not isinstance(record, dict):
            raise CmdContractError(
                f"SS2.14:{domain} baseline record is not a "
                f"mapping: {type(record).__name__}; fail-closed")
        kind = record.get("record_kind")
        # Round-13 fix batch 8 (7886681103 Minor): an
        # unhashable record_kind (a list, a dict) died as a
        # bare TypeError from the set membership test; the
        # type guard refuses it with the registrar's error.
        if type(kind) is not str or kind not in allowed:
            raise CmdContractError(
                f"SS2.14:{domain} baseline record_kind "
                f"{kind!r} does not belong to this domain "
                "(record/domain correspondence table); "
                "fail-closed")
        # SS2.1 / SS2.14 closed key sets: a baseline input record
        # carries either the exact design business key set union
        # {record_kind} (write port generates its 14-field
        # INITIALIZATION_BASELINE UnifiedFormalRecordHeader) OR that
        # set PLUS the exact 14-field INITIALIZATION_BASELINE header
        # (any partial header, CMD fractal, wrong/forbidden
        # record_source or extra key is refused fail-closed).
        design_keys = _BASELINE_BODY_KEYS[kind] | {"record_kind"}
        full_keys = design_keys | RECORD_HEADER_FIELD_SET
        rec_keys = set(record)
        if rec_keys == full_keys:
            hdr = extract_record_header(
                record, object_kind=kind, domain=domain)
            if hdr.record_provenance_kind != "INITIALIZATION_BASELINE":
                raise CmdContractError(
                    f"SS2.1:{domain} baseline {kind} must carry "
                    "record_provenance_kind='INITIALIZATION_BASELINE', "
                    f"got {hdr.record_provenance_kind!r}")
        elif rec_keys != design_keys:
            # Round-13 fix batch 8 (7886681103 Minor): the
            # diagnostic sorts the record's keys BY REPR --
            # a record carrying a non-string key made the
            # plain sorted() in this very error message die
            # as a bare TypeError, masking the coded refusal.
            raise CmdContractError(
                f"SS2.14:{domain} baseline {kind} key set "
                f"{sorted(record, key=repr)} does not equal "
                f"the design closed set {sorted(design_keys)}"
                f"; missing="
                f"{sorted(design_keys - rec_keys)} surplus="
                f"{sorted(rec_keys - design_keys, key=repr)}"
                "; a legacy-shape record is refused, never "
                "silently carried")
        # RH-REG-02 Option B (Tony 2026-12-25): during single-watermark
        # initialization, trade_date is NOT the legacy Scope's original
        # issuance / approved business date (which must satisfy
        # valid_from <= local_date_utc8(ledger_as_of) < trade_date);
        # pass business_date=None for SCOPE_RECORD here while direct
        # callers of _validate_baseline_body_values continue to enforce
        # R2-03 equality against an explicit approved business_date.
        _validate_baseline_body_values(
            domain, kind, record,
            business_date=(
                None if kind == "SCOPE_RECORD" else business_date
            ))
        # RH-REG-02 Option B / SS9.11 G10 parity: enforce
        # valid_from <= local_date_utc8(ledger_as_of) for every
        # baseline record carrying valid_from (including baseline
        # ROLE_TENURE slots downgraded by UB-13 and non-selected
        # historical REGISTRY cycles), using the existing
        # Slice2Blocked(SNAPSHOT_COVERAGE_VALIDATION_FAILED) refusal.
        if ledger_as_of_date is not None and \
                "valid_from" in record and \
                record["valid_from"] is not None:
            _vf_iso = _iso_date_or_none(record["valid_from"])
            if _vf_iso is not None and _vf_iso > ledger_as_of_date:
                raise Slice2Blocked(
                    "SNAPSHOT_COVERAGE_VALIDATION_FAILED",
                    f"SS9.11 G10:{domain} baseline {kind} valid_from "
                    f"{_vf_iso} must be <= local_date_utc8("
                    f"ledger_as_of) {ledger_as_of_date}")
        key = _record_shape_key(domain, record)
        if key in seen_keys:
            raise CmdContractError(
                f"SS2.14:{domain} baseline records carry the "
                f"duplicate record key {key}; duplicate keys "
                "fold silently and are refused")
        seen_keys[key] = record
        if kind == "POOL_QUALIFICATION_RECORD":
            # Fix round 6 item 7: two baseline pool records
            # carrying the same QualificationKey under
            # different segment ids are a duplicate active-key
            # claim.  The round-5 shape keyed pool records by
            # segment id only, so both registered and the fold
            # surfaced downstream (projection / DB unique
            # index); the registrar refuses the duplicate key
            # here.  _segment_key is safe at this point: the
            # body-value guards above have already enforced
            # the structured four-field key.
            qkey = _segment_key(record)
            if qkey in seen_qkeys:
                raise CmdContractError(
                    f"SS2.14:{domain} baseline POOL records "
                    f"{seen_qkeys[qkey]!r} and "
                    f"{record.get('qualification_segment_id')!r} "
                    f"carry the same qualification_key {qkey}; "
                    "duplicate QualificationKeys are refused")
            seen_qkeys[qkey] = \
                record.get("qualification_segment_id")
        if domain == "REGISTRY_LIVE_IDENTITY":
            if type(record.get("is_live")) is not bool:
                raise CmdContractError(
                    "SS2.14:REGISTRY baseline record is_live "
                    "must be a bool (True or False); a missing "
                    "or None is_live is a ghost record that "
                    "pairs with nothing and is refused")
            if record["is_live"]:
                mainline_id = record.get("mainline_id")
                if mainline_id in live_mainlines:
                    raise CmdContractError(
                        "SS2.14:REGISTRY baseline carries more "
                        f"than one Live record for mainline "
                        f"{mainline_id}; at most one Live "
                        "identity per mainline may register")
                live_mainlines.add(mainline_id)
    refs = list(spec.get("source_asset_refs") or [])
    if any(type(ref) is not str for ref in refs):
        raise CmdContractError(
            f"SS2.14:{domain} source_asset_refs must be "
            "strings; a non-string ref is refused")
    if len(set(refs)) != len(refs):
        raise CmdContractError(
            f"SS2.14:{domain} source_asset_refs carry "
            "duplicates; the ref/digest pairing must be a "
            "bijection and duplicates are refused")


def _materialize_spec_field(spec, domain, field, *, item_kind):
    """Materialise one iterable spec field into a list ONCE
    (fix round 5 residual R3).  A bare string is refused rather
    than split into characters; a mapping is refused rather
    than iterated by key; every item must be of ``item_kind``."""
    value = spec.get(field)
    if value is None:
        return []
    if isinstance(value, (str, bytes, dict)):
        raise CmdContractError(
            f"SS2.14:{domain} baseline spec field {field} "
            f"must be an iterable of {item_kind.__name__}, not "
            f"a {type(value).__name__}; fail-closed")
    try:
        items = list(value)
    except TypeError:
        raise CmdContractError(
            f"SS2.14:{domain} baseline spec field {field} is "
            "not iterable; fail-closed") from None
    for item in items:
        if not isinstance(item, item_kind):
            raise CmdContractError(
                f"SS2.14:{domain} baseline spec field {field} "
                f"carries a {type(item).__name__}, expected "
                f"{item_kind.__name__}; fail-closed")
    return items


def _normalize_domain_specs(domain_specs):
    """One-shot spec normalisation at the registrar's door
    (fix round 5 residual R3): every domain spec's records,
    source_fact_bodies, source_asset_refs, source_digests and
    historical_entries are materialised into lists EXACTLY
    once, and the SAME materialised lists are what validation
    checks and what the registrar persists.  The round-4 shape
    let a caller pass a generator: the shape check consumed it
    (seeing the full set), the registrar's own materialisation
    then saw the exhausted empty set, and POOL / ROLE / FADE /
    ANNOTATION specs could persist records that were never the
    validated ones (or none at all)."""
    if not isinstance(domain_specs, dict):
        raise CmdContractError(
            "SS2.14:domain_specs must be a mapping of domain "
            "to baseline spec; fail-closed")
    normalized = {}
    for domain, spec in domain_specs.items():
        if not isinstance(spec, dict):
            raise CmdContractError(
                f"SS2.14:{domain} baseline spec is not a "
                "mapping; fail-closed")
        spec = dict(spec)
        spec["records"] = _materialize_spec_field(
            spec, domain, "records", item_kind=dict)
        spec["source_fact_bodies"] = _materialize_spec_field(
            spec, domain, "source_fact_bodies", item_kind=dict)
        spec["source_asset_refs"] = _materialize_spec_field(
            spec, domain, "source_asset_refs", item_kind=str)
        spec["source_digests"] = _materialize_spec_field(
            spec, domain, "source_digests", item_kind=str)
        if spec.get("historical_entries") is not None:
            spec["historical_entries"] = _materialize_spec_field(
                spec, domain, "historical_entries", item_kind=dict)
        normalized[domain] = spec
    return normalized


def _validate_baseline_cross_domain_pairing(
        domain_specs, entries, *,
        registry_snapshot_version):
    """Round-13 fix batch 8 (7886550728 item 2, same-batch
    close-out): the companion domains' baseline records must
    pair with the identity baseline they extend.  A FADE /
    ANNOTATION / ROLE_TENURE baseline record whose
    (mainline_id, identity_cycle_id) appears in NO Registry
    baseline record and NO historical identity entry is a
    ghost cycle -- it would seed reduction state for an
    identity that never existed (the pre-fix registration
    accepted all three shapes silently).  And two ACTIVE
    tenures for one (mainline_id, identity_cycle_id,
    role_type) slot make the active-tenure read arbitrary.
    Both shapes are refused at registration.  The codes are
    SELF-CHOSEN (the frozen text carries no literal for a
    registration pairing guard).

    Round-13 fix batch 9 (Mira pre-review 7897914853, the one
    remaining must-fix of batch 8): the pairing guard now also
    covers ACTIVE_POOL_T_MINUS_1 baseline segments.  Batch 8
    closed the ghost shapes for SAME_DAY / FADE / ANNOTATION,
    but a MAINLINE pool segment whose qualification_key
    domain_id and identity_cycle_id named an identity no
    Registry baseline record and no historical entry carries
    still registered REGISTERED with a VERIFIED ACTIVE_POOL
    envelope -- the same ghost-seeding shape, one domain over.
    A MAINLINE baseline pool segment must now pair on all
    three legs: (domain_id, identity_cycle_id) against the
    Registry cycle set above, registry_identity_ref against
    the Registry baseline domain it names, and
    scope_version_ref against a Scope baseline record of the
    same (mainline, cycle).  The three codes are SELF-CHOSEN.
    Non-MAINLINE segments (the INDEPENDENT_TWO_BOARD path
    names no mainline identity) and records too malformed to
    carry a structured MAINLINE qualification_key are left to
    the shape guards, exactly as before.

    Round-13 fix batch 10 (Mira re-review 7898563782, the one
    remaining must-fix of batch 9): the registry leg in batch
    9 was shape-only -- any REGISTRY_LIVE_IDENTITY:<non-empty>
    string passed, including suffixes naming no version this
    initialization produces (cmd-test-ml-ghost,
    v9-nonexistent both registered), and the paired positive
    fixture itself carried v0-baseline while the Registry
    snapshot version this initialization produces is v1.
    Option 1 (true binding) is implemented: the ref must
    EQUAL registry_snapshot_version, the version
    _produce_snapshot will mint for REGISTRY_LIVE_IDENTITY
    in this same transaction (revision = existing version
    rows + 1), computed by the caller under the producer's
    own rule.  SS2.10.2 fixes the ref as the admission-time
    companion REGISTRY_LIVE_IDENTITY snapshot_version,
    exactly equal to the companion_bindings version, and
    the command leg already enforces the same equality
    (REGISTRY_IDENTITY_REF_MISMATCH).  The code stays
    BASELINE_POOL_REGISTRY_REF_UNPAIRED (SELF-CHOSEN)."""
    cycles = set()
    for record in domain_specs[
            "REGISTRY_LIVE_IDENTITY"].get("records") or []:
        if isinstance(record, dict) and \
                type(record.get("mainline_id")) is str and \
                type(record.get("identity_cycle_id")) is str:
            cycles.add((record["mainline_id"],
                        record["identity_cycle_id"]))
    for entry in entries or []:
        if isinstance(entry, dict) and \
                type(entry.get("mainline_id")) is str and \
                type(entry.get("identity_cycle_id")) is str:
            cycles.add((entry["mainline_id"],
                        entry["identity_cycle_id"]))

    def _require_paired(domain, record):
        key = (record.get("mainline_id"),
               record.get("identity_cycle_id"))
        if key not in cycles:
            raise CmdContractError(
                "BASELINE_RECORD_CYCLE_UNPAIRED:SS2.14:"
                f"{domain} baseline record "
                f"{record.get('record_kind')} names identity "
                f"cycle {key}, which no Registry baseline "
                "record and no historical identity entry "
                "carries; the initialization fails closed")

    active_slots = {}
    for record in domain_specs[
            "SAME_DAY_ROLE_AS_OF_T"].get("records") or []:
        if not isinstance(record, dict):
            continue
        _require_paired("SAME_DAY_ROLE_AS_OF_T", record)
        if record.get("valid_to") is None and \
                record.get("ended_trade_date") is None and \
                record.get(
                    "revoked_or_replaced_trade_date") is None:
            slot = (record.get("mainline_id"),
                    record.get("identity_cycle_id"),
                    record.get("role_type"))
            if slot in active_slots:
                raise CmdContractError(
                    "BASELINE_TENURE_DOUBLE_ACTIVE:SS2.14:"
                    "two ACTIVE baseline tenures for role "
                    f"slot {slot} (records "
                    f"{active_slots[slot]!r} and "
                    f"{record.get('role_record_id')!r}); the "
                    "initialization fails closed")
            active_slots[slot] = record.get("role_record_id")
    for domain in ("FORMAL_FADE_CMD", "FORMAL_ANNOTATION"):
        for record in domain_specs[domain].get(
                "records") or []:
            if isinstance(record, dict):
                _require_paired(domain, record)
    scope_keys = set()
    for record in domain_specs[
            "LIVE_SCOPE"].get("records") or []:
        if isinstance(record, dict) and \
                type(record.get("mainline_id")) is str and \
                type(record.get("identity_cycle_id")) is str and \
                type(record.get("scope_version")) is str:
            scope_keys.add((record["mainline_id"],
                            record["identity_cycle_id"],
                            record["scope_version"]))
    for record in domain_specs[
            "ACTIVE_POOL_T_MINUS_1"].get("records") or []:
        if not isinstance(record, dict):
            continue
        qkey = record.get("qualification_key")
        if not isinstance(qkey, dict) or \
                qkey.get("domain_type") != "MAINLINE":
            continue
        pair = (qkey.get("domain_id"),
                record.get("identity_cycle_id"))
        if pair not in cycles:
            raise CmdContractError(
                "BASELINE_POOL_IDENTITY_UNPAIRED:SS2.14:"
                "an ACTIVE_POOL baseline record "
                f"{record.get('qualification_segment_id')!r} "
                f"names identity cycle {pair} through its "
                "MAINLINE qualification_key domain_id and its "
                "identity_cycle_id, which no Registry baseline "
                "record and no historical identity entry "
                "carries; the initialization fails closed")
        registry_ref = record.get("registry_identity_ref")
        if registry_ref != registry_snapshot_version:
            raise CmdContractError(
                "BASELINE_POOL_REGISTRY_REF_UNPAIRED:SS2.14:"
                "an ACTIVE_POOL baseline record "
                f"{record.get('qualification_segment_id')!r} "
                "carries registry_identity_ref "
                f"{registry_ref!r}, which does not equal "
                f"{registry_snapshot_version!r}, the "
                "REGISTRY_LIVE_IDENTITY snapshot version "
                "this initialization itself produces "
                "(SS2.10.2: the ref is the admission-time "
                "companion identity snapshot version, "
                "exactly); the initialization fails closed")
        scope_key = (pair[0], pair[1],
                     record.get("scope_version_ref"))
        if scope_key not in scope_keys:
            raise CmdContractError(
                "BASELINE_POOL_SCOPE_UNPAIRED:SS2.14:"
                "an ACTIVE_POOL baseline record "
                f"{record.get('qualification_segment_id')!r} "
                f"names scope_version_ref {scope_key[2]!r} "
                f"for identity cycle {pair}, which no Scope "
                "baseline record of that cycle carries; the "
                "initialization fails closed")



def _validate_registry_baseline(*, environment_kind, spec, scope_spec,
                                source_port=None):
    """SS2.14 five-point completeness verification for the identity
    baseline (fix round item 5).  Raises CmdContractError on any
    failure; returns the normalised payload pieces.

    Fix round 13 item 4 (S2-03): the port-resolution leg and the
    pure validation leg are separate layers.  This entry point owns
    the shape / pairing checks and the port resolution (through
    _resolve_source_enum); every check after resolution lives in
    _validate_registry_baseline_attested, which takes the resolved
    enumeration as a pure value -- unit tests exercise that layer
    directly, with no injected port, no stand-in binding and no
    store.  The former ``store`` parameter was never used inside
    this function and is removed; ``binding`` is narrowed to the
    one field actually read, ``environment_kind``.
    """
    # Fix round 4 item 2: shape checks run BEFORE the five-point
    # machinery, so it never operates on folded record sets.
    _validate_baseline_record_shapes(
        "REGISTRY_LIVE_IDENTITY", spec)
    _validate_baseline_record_shapes(
        "LIVE_SCOPE", scope_spec or {})
    records = spec.get("records") or []
    entries = spec.get("historical_entries")
    if entries is None:
        raise CmdContractError(
            "SS2.14:the REGISTRY_LIVE_IDENTITY baseline must carry "
            "historical_identity_root_sets (empty tuple only with "
            "the zero-history enumeration proof); None fails closed")
    entries = [dict(e) for e in entries]
    source_refs = tuple(spec.get("source_asset_refs") or ())
    source_digests = tuple(spec.get("source_digests") or ())
    if len(source_refs) != len(source_digests) or not source_refs:
        raise CmdContractError(
            "SS2.14:source_asset_refs / source_digests must be "
            "non-empty and pairwise equal in length")
    digest_by_ref = dict(zip(source_refs, source_digests))
    for digest in source_digests:
        if len(digest) != 64 or \
                any(c not in "0123456789abcdef" for c in digest):
            raise CmdContractError(
                "SS2.14:source_digests must be 64 lowercase hex")
    # Point 2 + entry shape: unique (mainline, cycle) keys, sorted
    # unique non-empty Root sets, source pairing.
    seen_keys = set()
    for entry in entries:
        key = (entry["mainline_id"], entry["identity_cycle_id"])
        if key in seen_keys:
            raise CmdContractError(
                f"SS2.14:duplicate historical entry key {key}")
        seen_keys.add(key)
        roots = tuple(entry["canonical_member_root_ids"])
        if not roots or tuple(sorted(set(roots))) != roots:
            raise CmdContractError(
                "SS2.14:canonical_member_root_ids must be non-empty "
                "sorted unique (five-point check 2)")
        entry["canonical_member_root_ids"] = roots
        if entry.get("identity_status") not in (
                "confirmed", "void_duplicate", None):
            raise CmdContractError(
                "SS2.14:identity_status outside the closed set")
        if environment_kind == "FORMAL" and \
                entry.get("identity_status") is None:
            raise CmdContractError(
                "SS2.14:formal-environment historical entries "
                "require an explicit identity_status")
        if entry["source_ref"] not in digest_by_ref:
            raise CmdContractError(
                "SS2.14:entry source_ref must belong to "
                "source_asset_refs (five-point check, source pairing)")
        if entry["source_digest"] != digest_by_ref[entry["source_ref"]]:
            raise CmdContractError(
                "SS2.14:entry source_digest must equal the "
                "source_digests item paired with its source_ref")
    entries.sort(key=lambda e: (e["mainline_id"], e["identity_cycle_id"]))
    # Point 1: entry keys == H_baseline_non_live U H_source_enum.
    # Fix round 3 item 4: H_source_enum is the enumeration of
    # the bound source assets THEMSELVES, resolved through the
    # source-asset enumeration port injected into the service --
    # a spec-external source (design L1614 / L1617-1619).  The
    # round-2 shape derived it from the entries' own bindings,
    # which made the bijection an identity that could never
    # fire: a caller deleting one historical identity from the
    # records, the entries and the reported set in lockstep
    # passed undetected.  No port bound, an unresolvable ref,
    # or a content digest that does not recompute from the
    # resolved asset all fail closed.
    if source_port is None:
        raise CmdContractError(
            "SS2.14:no source-asset enumeration port is bound "
            "to the service; H_source_enum cannot be verified "
            "against a spec-external source and initialization "
            "fails closed (five-point check 1)")
    attested = _resolve_source_enum(
        source_port, source_refs, digest_by_ref)
    return _validate_registry_baseline_attested(
        spec=spec, scope_spec=scope_spec, entries=entries,
        attested=attested)


def _resolve_source_enum(source_port, source_refs, digest_by_ref):
    """Resolve the bound source assets through the enumeration
    port (fix round 3 item 4, split out in fix round 13 item 4).

    Returns {(mainline_id, identity_cycle_id): (ref, identity)}
    covering every identity the bound assets enumerate.  An
    unresolvable ref, a content digest that does not recompute
    from the resolved asset, or one identity enumerated twice all
    fail closed.
    """
    attested = {}
    for ref in source_refs:
        asset = source_port(ref, digest_by_ref[ref])
        if asset is None:
            raise CmdContractError(
                f"SS2.14:source asset {ref} cannot be resolved "
                "through the enumeration port; fail-closed "
                "(five-point check 1)")
        identities = asset.get("historical_identities") or ()
        if source_asset_content_digest(ref, identities) != \
                digest_by_ref[ref]:
            raise CmdContractError(
                f"SS2.14:source asset {ref} content does not "
                "recompute to the bound source_digest; "
                "fail-closed (five-point check 1)")
        for ident in identities:
            ident_key = (ident["mainline_id"],
                         ident["identity_cycle_id"])
            if ident_key in attested:
                raise CmdContractError(
                    f"SS2.14:the bound source assets enumerate "
                    f"{ident_key} twice; fail-closed "
                    "(five-point check 1)")
            attested[ident_key] = (ref, ident)
    return attested


def _validate_registry_baseline_attested(*, spec, scope_spec,
                                         entries, attested):
    """Pure-value leg of the SS2.14 five-point verification (fix
    round 13 item 4): every check that runs AFTER the source
    enumeration has been resolved.  ``entries`` are the normalised
    entries (Root sets as tuples, sorted) and ``attested`` is the
    resolved enumeration mapping returned by
    _resolve_source_enum -- both plain values, so this layer is
    testable with no port, no store and no binding object.
    """
    records = spec.get("records") or []
    seen_keys = {(e["mainline_id"], e["identity_cycle_id"])
                 for e in entries}
    non_live_keys = {
        (r["mainline_id"], r["identity_cycle_id"])
        for r in records if r.get("is_live") is False}
    source_enum_keys = set(attested)
    if spec.get("source_enum_keys") is not None:
        reported_keys = {
            tuple(k) for k in spec["source_enum_keys"]}
        if reported_keys != source_enum_keys:
            raise CmdContractError(
                "SS2.14:caller-reported source_enum_keys "
                f"{sorted(reported_keys)} do not equal the set "
                f"enumerated by the bound source assets "
                f"{sorted(source_enum_keys)} (five-point check 1; "
                "the report is verified, never trusted)")
    if seen_keys != non_live_keys | source_enum_keys:
        raise CmdContractError(
            "SS2.14:entry key set must equal H_baseline_non_live "
            "union H_source_enum exactly (five-point check 1, "
            f"bijection); entries={sorted(seen_keys)} "
            f"expected={sorted(non_live_keys | source_enum_keys)}")
    # Point 1 second half: every entry must have a backing
    # non-Live REGISTRY baseline record whose identity_status
    # agrees with the entry's.  The entry's ROOT SET is attested
    # by the bound SOURCE ASSET through the enumeration port
    # (the attested leg below), never by the backing record:
    # SS2.5.1 RegistryRecord carries no member_root_ids, so the
    # round-2/3 record-side roots equality is replaced by the
    # source-asset attestation (fix round 5 item 1.3 -- the
    # binding is re-pointed at the asset, not weakened to entry
    # self-certification: the asset is spec-external, resolved
    # through the port and digest-recomputed above).
    records_by_key = {
        (r["mainline_id"], r["identity_cycle_id"]): r
        for r in records}
    # Fix round 3 item 3: the record-side identity_status closed
    # set (the entry side is checked above).
    for record in records:
        if record.get("identity_status") not in (
                "confirmed", "void_duplicate", None):
            raise CmdContractError(
                "SS2.14:REGISTRY baseline record identity_status "
                "outside the closed set {confirmed, "
                "void_duplicate, None} (five-point check 1, "
                "status closed set)")
    for entry in entries:
        entry_key = (entry["mainline_id"],
                     entry["identity_cycle_id"])
        backing = records_by_key.get(entry_key)
        if backing is None or backing.get("is_live") is not False:
            raise CmdContractError(
                f"SS2.14:historical entry {entry_key} has no "
                "backing non-Live REGISTRY baseline record; its "
                "Root set is unattested (five-point check 1, "
                "source attestation)")
        # Fix round 3 item 3: entry status must equal the
        # backing record's status -- a void entry paired with a
        # confirmed record would otherwise slip a UB-06-barred
        # identity past the restart gate on the record's say-so.
        if backing.get("identity_status") != \
                entry.get("identity_status"):
            raise CmdContractError(
                f"SS2.14:historical entry {entry_key} "
                "identity_status does not equal the "
                "identity_status of its backing baseline record "
                "(five-point check 1, status pairing)")
        # Fix round 3 item 4: the entry must be enumerated by
        # the very source asset it binds, with the attested
        # roots and status -- caller data (entries and records
        # alike) can no longer certify itself.
        _att = attested.get(entry_key)
        if _att is None or _att[0] != entry["source_ref"]:
            raise CmdContractError(
                f"SS2.14:historical entry {entry_key} is not "
                "enumerated by the source asset it binds "
                f"({entry['source_ref']}); fail-closed "
                "(five-point check 1, source enumeration)")
        if tuple(_att[1].get("canonical_member_root_ids")
                 or ()) != entry["canonical_member_root_ids"]:
            raise CmdContractError(
                f"SS2.14:historical entry {entry_key} "
                "canonical_member_root_ids do not equal the "
                "source-asset attested roots element-for-element "
                "(five-point check 1, source enumeration)")
        # Fix round 6 item 1 (five-point check 1): the backing
        # record's canonical_subject_key must be a MEMBER of
        # the attested Root set.  Round 5 attested the entry's
        # roots and paired the record's status but never
        # checked the record's canonical key: a backing record
        # naming root-z against attested roots (root-a,
        # root-b) registered cleanly, and the persisted
        # baseline then fed the RESTART divergence guard an
        # unverified subject key.
        if backing.get("canonical_subject_key") not in \
                entry["canonical_member_root_ids"]:
            raise CmdContractError(
                f"SS2.14:historical entry {entry_key} backing "
                "record canonical_subject_key "
                f"{backing.get('canonical_subject_key')!r} is "
                "not a member of the attested "
                "canonical_member_root_ids "
                f"{entry['canonical_member_root_ids']} "
                "(five-point check 1, canonical membership)")
        if _att[1].get("identity_status") != \
                entry.get("identity_status"):
            raise CmdContractError(
                f"SS2.14:historical entry {entry_key} "
                "identity_status does not equal the source-asset "
                "attested status (five-point check 1, source "
                "enumeration)")
    # SourceFactBody pairing (SS2.14; fix round 3 item 5:
    # the pairing lives in _validate_source_facts, pairs on key
    # AND full body, and runs for every domain -- the registrar
    # invokes it for the other six domains in its domain loop).
    _validate_source_facts("REGISTRY_LIVE_IDENTITY", spec)
    # Point 3: entry cycle keys differ from every Live cycle key,
    # and baseline Live identities are pairwise Root-disjoint via
    # the cross-baseline LIVE_SCOPE pairing.
    live_records = [r for r in records if r.get("is_live") is True]
    live_keys = {
        (r["mainline_id"], r["identity_cycle_id"]) for r in live_records}
    if seen_keys & live_keys:
        raise CmdContractError(
            "SS2.14:a historical entry names a current Live cycle "
            "(five-point check 3, cycle inequality)")
    scope_records = (scope_spec or {}).get("records") or []
    live_root_sets = []
    for record in live_records:
        matches = [
            s for s in scope_records
            if s.get("mainline_id") == record["mainline_id"]
            and s.get("identity_cycle_id") ==
            record["identity_cycle_id"]
            and s.get("scope_version") ==
            record["current_scope_version"]]
        if len(matches) != 1:
            raise CmdContractError(
                "SS2.14:each baseline Live identity must pair with "
                "exactly one LIVE_SCOPE baseline ScopeRecord by "
                "(mainline_id, identity_cycle_id, "
                "current_scope_version) (five-point check 3)")
        # Fix round 6 item 1 (five-point check 3): the Live
        # record's canonical_subject_key must be a member of
        # its paired Scope record's member_root_ids -- the
        # same unverified-canonical hole as check 1, on the
        # Live side.
        if record.get("canonical_subject_key") not in \
                matches[0]["member_root_ids"]:
            raise CmdContractError(
                "SS2.14:baseline Live identity "
                f"{record['mainline_id']} canonical_subject_key "
                f"{record.get('canonical_subject_key')!r} is "
                "not a member of its paired Scope "
                "member_root_ids "
                f"{matches[0]['member_root_ids']} (five-point "
                "check 3, canonical membership)")
        # SS2.14 (fix round 5 item 1.3): the Live Root set is
        # TAKEN FROM the paired ScopeRecord -- the design's
        # cross-baseline pairing path -- because RegistryRecord
        # carries no member_root_ids; there is no record-side
        # Root set left to diverge from the Scope's.
        live_root_sets.append(
            (record["mainline_id"],
             frozenset(matches[0]["member_root_ids"])))
    # Reverse pairing (fix round 2 group 3): every baseline
    # LIVE_SCOPE record must pair back to exactly one Live REGISTRY
    # record -- a surplus scope record is refused, never seeded.
    for scope_record in scope_records:
        back = [
            r for r in live_records
            if r["mainline_id"] == scope_record.get("mainline_id")
            and r["identity_cycle_id"] ==
            scope_record.get("identity_cycle_id")
            and r.get("current_scope_version") ==
            scope_record.get("scope_version")]
        if len(back) != 1:
            raise CmdContractError(
                "SS2.14:each baseline LIVE_SCOPE record must pair "
                "with exactly one Live REGISTRY baseline record "
                "by (mainline_id, identity_cycle_id, "
                "current_scope_version); a surplus or orphaned "
                "scope record is refused (five-point check 3, "
                "reverse pairing)")
    for i, (mid_a, roots_a) in enumerate(live_root_sets):
        for mid_b, roots_b in live_root_sets[i + 1:]:
            if roots_a & roots_b:
                raise CmdContractError(
                    f"SS2.14/UB-17:baseline Live identities {mid_a} "
                    f"and {mid_b} share Roots; dual-Live is "
                    "forbidden (five-point check 3)")
    # Point 4: the empty entry set needs the full zero-history
    # enumeration proof.
    if not entries:
        coverage = spec.get("baseline_coverage") or {}
        enumeration = coverage.get("coverage_enumeration") or {}
        if non_live_keys or source_enum_keys or \
                enumeration.get("enumeration_status") != "VERIFIED":
            raise CmdContractError(
                "SS2.14:an empty historical_identity_root_sets "
                "requires H_baseline_non_live empty, "
                "coverage_enumeration VERIFIED and H_source_enum "
                "empty (five-point check 4)")
    return entries


def _baseline_enumeration_status(spec, domain):
    """SS2.14 registrar pre-check (round-13 residual fix
    batch 4, 7882515475 item 1): the caller's baseline_coverage
    attestation status, read through isinstance guards only --
    a non-record coverage or coverage_enumeration (a truthy
    string, a number) is a contract refusal, never the bare
    AttributeError the chained .get form raised on df627a95."""
    coverage = spec.get("baseline_coverage") \
        if isinstance(spec, dict) else None
    enumeration = coverage.get("coverage_enumeration") \
        if isinstance(coverage, dict) else None
    status = enumeration.get("enumeration_status") \
        if isinstance(enumeration, dict) else None
    if not isinstance(coverage, dict) or \
            status not in ("VERIFIED", "UNKNOWN"):
        raise CmdContractError(
            f"SS2.14:{domain} baseline spec must carry "
            "baseline_coverage.coverage_enumeration."
            "enumeration_status as an explicit caller "
            "attestation (VERIFIED or UNKNOWN); a missing "
            "coverage is refused, never defaulted to "
            "VERIFIED")
    return status


def register_initialization_baselines(service, *, actor, run_scope,
                                      trade_date,
                                      initialization_manifest_id,
                                      domain_specs,
                                      ledger_as_of=None) -> list:
    """SS2.14 / SS6.1 initialization baselines (slice-2 fix round
    item 5).  ``domain_specs`` maps each of the seven formal domains
    to {"kind", "records", "source_asset_refs", "source_digests",
    ...}; REGISTRY additionally carries historical_entries /
    source_enum_keys / baseline_coverage and LIVE_SCOPE its paired
    records.  Hard rules: FORMAL environments are refused outright
    (formal initialization stays BLOCKED until separately
    approved); a second registration in one environment is refused;
    PRIOR_ROLE_T_MINUS_1 never carries role records and its
    DERIVED_SHARED_BASELINE binds the SAME_DAY baseline created in
    this same batch by its real baseline_id; trade_date is a
    caller-supplied, calendar-verified trading day (never a
    hardcoded literal)."""
    store = service._store
    binding = service._binding
    if binding.environment_kind == "FORMAL":
        raise CmdContractError(
            "SS6.1:formal-environment initialization is BLOCKED "
            "until the formal first order is separately approved; "
            "no baseline may be written for a FORMAL binding")
    if set(domain_specs or {}) != set(SEVEN_FORMAL_DOMAINS):
        raise CmdContractError(
            "SS6.1:initialization requires exactly the seven "
            f"formal domains, got {sorted(domain_specs or {})}")
    # Fix round 5 residual R3: normalise every spec ONCE here;
    # validation and persistence below consume the same
    # materialised lists (see _normalize_domain_specs).
    domain_specs = _normalize_domain_specs(domain_specs)
    if type(trade_date) is not str or not trade_date:
        raise CmdContractError(
            "SS6.1:InitializationManifest.trade_date is required")
    # Round-13 fix batch 8 (7886681103 item 3 + 7886550728
    # item 4): the manifest ledger watermark is REQUIRED and
    # must be an aware datetime.  The pre-fix default minted
    # _now() for the five non-T-1 domains (an assembly-clock
    # watermark the manifest never approved) and a string
    # watermark died as a bare AttributeError inside the T-1
    # guard.  Both codes are SELF-CHOSEN (the frozen text
    # states the SS2.3.1 rule but names no literal for the
    # registrar entrance).
    if ledger_as_of is None:
        raise CmdContractError(
            "INITIALIZATION_LEDGER_AS_OF_REQUIRED:SS2.3.1:"
            "the initialization manifest must supply its "
            "ledger_as_of watermark; the registrar never "
            "mints an assembly-clock default")
    if not isinstance(ledger_as_of, datetime) or \
            ledger_as_of.tzinfo is None or \
            ledger_as_of.utcoffset() is None:
        raise CmdContractError(
            "INITIALIZATION_LEDGER_AS_OF_MALFORMED:SS2.3.1:"
            "ledger_as_of must be a timezone-aware datetime, "
            f"got {ledger_as_of!r}")
    calendar = getattr(service, "_calendar_port", None)
    if calendar is None:
        raise CmdContractError(
            "SS6.1:the M01 read_calendar fixed reference is not "
            "supplied; InitializationManifest.trade_date cannot be "
            "verified and initialization fails closed")
    calendar_day = calendar(trade_date)
    if calendar_day is None or calendar_day[0] is not True:
        raise CmdContractError(
            f"SS6.1:trade_date {trade_date} is not a trading day "
            "in the pinned M01 calendar (trade_calendar:SSE)")
    rows = []
    from core.contracts.cmd import environment_lock_key
    with store.transaction():
        store.acquire_environment_lock(
            environment_lock_key(binding.binding_digest))
        existing = store.fetch_rows(
            "initialization_baseline",
            {"environment_binding_digest": binding.binding_digest})
        if existing:
            raise CmdContractError(
                "SS6.1.3:a successful initialization result is "
                "already registered for this environment; a second "
                "initialization is BLOCKED (duplicate registration "
                "guard)")
        prior_registrations = [
            r for r in store.fetch_rows(
                "snapshot_production_registration",
                {"environment_binding_digest": binding.binding_digest})
            if r["production_kind"] == "INITIALIZATION"]
        if prior_registrations:
            raise CmdContractError(
                "SS6.1.3:an INITIALIZATION production registration "
                "already exists for this environment; a second "
                "initialization is BLOCKED")
        registry_spec = domain_specs["REGISTRY_LIVE_IDENTITY"]
        if registry_spec.get("kind") not in (
                "CONSTRUCTED_RECORDS", "VERIFIED_LEGAL_EMPTY"):
            raise CmdContractError(
                "SS2.14:the identity baseline kind must be "
                "CONSTRUCTED_RECORDS or VERIFIED_LEGAL_EMPTY for "
                "historical_identity_root_sets to be non-None")
        entries = _validate_registry_baseline(
            environment_kind=binding.environment_kind,
            spec=registry_spec,
            scope_spec=domain_specs["LIVE_SCOPE"],
            source_port=getattr(
                service, "_source_asset_port", None))
        # Round-13 fix batch 8 (7886550728 item 2): the
        # cross-domain pairing guard runs on the validated
        # specs before any baseline row is written.
        # Round-13 fix batch 10 (7898563782): the Registry
        # snapshot version this initialization will produce,
        # computed under _produce_snapshot's own rule
        # (revision = existing version rows + 1); the pairing
        # guard binds pool registry refs to it exactly.
        _registry_version_rows = store.fetch_rows(
            "snapshot_version_registry",
            {"environment_binding_digest":
             binding.binding_digest,
             "snapshot_domain": "REGISTRY_LIVE_IDENTITY"})
        _validate_baseline_cross_domain_pairing(
            domain_specs, entries,
            registry_snapshot_version=(
                "REGISTRY_LIVE_IDENTITY:v"
                f"{len(_registry_version_rows) + 1}"))
        # SAME_DAY first: its real baseline_id is the one and only
        # role_baseline_id the PRIOR domain may bind.
        ordered = ["SAME_DAY_ROLE_AS_OF_T"] + [
            d for d in SEVEN_FORMAL_DOMAINS
            if d != "SAME_DAY_ROLE_AS_OF_T"]
        baseline_ids = {}
        headed_records_by_domain = {}
        for domain in ordered:
            spec = domain_specs[domain]
            kind = spec.get("kind")
            if kind not in ("CONSTRUCTED_RECORDS",
                            "VERIFIED_LEGAL_EMPTY", "UNKNOWN_INITIAL",
                            "DERIVED_SHARED_BASELINE"):
                raise CmdContractError(
                    f"SS2.14:baseline_kind {kind!r} outside the "
                    "four-value closed set")
            # Fix round 3 item 5: DERIVED_SHARED_BASELINE is the
            # PRIOR_ROLE_T_MINUS_1 shape only (design C6.2); any
            # other domain claiming it is refused.
            if kind == "DERIVED_SHARED_BASELINE" and \
                    domain != "PRIOR_ROLE_T_MINUS_1":
                raise CmdContractError(
                    "SS2.14:DERIVED_SHARED_BASELINE is reserved "
                    f"for PRIOR_ROLE_T_MINUS_1; domain {domain} "
                    "may not claim it")
            records = list(spec.get("records") or [])
            # SS2.14 (fix round 2 group 3): kind / records
            # consistency -- VERIFIED_LEGAL_EMPTY, UNKNOWN_INITIAL
            # and DERIVED_SHARED_BASELINE never carry records.
            # Fix round 5: this consistency refusal runs BEFORE
            # the per-record shape checks, so a record planted
            # under a non-constructed kind is refused for the
            # kind violation itself, not for its shape.
            if kind in ("VERIFIED_LEGAL_EMPTY", "UNKNOWN_INITIAL",
                        "DERIVED_SHARED_BASELINE") and records:
                raise CmdContractError(
                    f"SS2.14:baseline_records must be () for kind "
                    f"{kind} (design SS2.14 record-carrying rule); "
                    "records under a non-constructed kind are "
                    "refused")
            # Fix round 4 item 2: per-domain record shape
            # checks (kind/domain correspondence, unique record
            # keys, REGISTRY is_live / single-Live rules,
            # source_asset_refs dedup) for every domain.
            _validate_baseline_record_shapes(
                domain, spec, business_date=trade_date,
                ledger_as_of_date=_local_date8(ledger_as_of))
            if domain == "LIVE_SCOPE":
                # SS2.6.2 (Codex round-2 R2-04 increment;
                # round-13 fix batch 7): a baseline Scope
                # record's source binding is verified at
                # registration through the same fixed-asset
                # port as the command leg -- the recomputed
                # asset digest must equal the record's
                # source_digest, the mapping ref must bind,
                # and the asset member sets / as-of / cutoff
                # must equal the record's.  No port bound, a
                # missing asset or any mismatch fails the
                # whole initialization closed.
                _verify_baseline_scope_assets(service, spec)
            # SS2.14 (fix round 2 group 3): baseline_coverage is a
            # required caller attestation on every domain spec --
            # the registrar stores exactly what the caller states
            # and NEVER fabricates a VERIFIED default.
            coverage = spec.get("baseline_coverage")
            enumeration_status = _baseline_enumeration_status(
                spec, domain)
            # Round-13 residual fix batch 2, R1: the attestation
            # is BOUND, uniformly for all seven domains -- a
            # VERIFIED claim without its fixed source ref, its
            # enumerated ObjectKey set and a content digest that
            # recomputes over that set is refused here, before
            # anything is persisted.
            _require_attested_coverage(domain, coverage)
            # Fix round 3 item 5: an UNKNOWN_INITIAL spec may not
            # attest its own coverage as VERIFIED -- an unknown
            # initial state cannot verify its own enumeration.
            if kind == "UNKNOWN_INITIAL" and \
                    enumeration_status == "VERIFIED":
                raise CmdContractError(
                    "SS2.14:UNKNOWN_INITIAL baseline for "
                    f"{domain} may not attest coverage VERIFIED; "
                    "an unknown initial state cannot verify its "
                    "own enumeration")
            # Fix round 3 item 5: SourceFactBody pairing runs
            # for every domain, not only REGISTRY (design
            # L1583); REGISTRY's runs inside
            # _validate_registry_baseline above.
            if domain != "REGISTRY_LIVE_IDENTITY":
                _validate_source_facts(domain, spec)
            # SS2.1 / SS2.1.1 write port: attach the 14-field
            # INITIALIZATION_BASELINE UnifiedFormalRecordHeader to
            # every CONSTRUCTED_RECORDS baseline record before
            # persisting to initialization_baseline, snapshot and
            # pool projection.
            headed_records = [
                _attach_baseline_record_header(
                    domain, r["record_kind"], r, spec=spec,
                    initialization_manifest_id=initialization_manifest_id)
                for r in records
            ]
            headed_records_by_domain[domain] = headed_records
            baseline_id = _uid("base")
            baseline_ids[domain] = baseline_id
            payload = {
                "initialization_manifest_id":
                    initialization_manifest_id,
                "trade_date": trade_date,
                "run_scope": run_scope,
                "baseline_records": headed_records,
                "source_asset_refs":
                    list(spec.get("source_asset_refs") or ()),
                "source_digests":
                    list(spec.get("source_digests") or ()),
                "source_fact_bodies":
                    list(spec.get("source_fact_bodies") or ()),
                "baseline_coverage": coverage,
            }
            if domain == "REGISTRY_LIVE_IDENTITY":
                payload["historical_identity_root_sets"] = entries
            if domain == "SAME_DAY_ROLE_AS_OF_T":
                payload["role_baseline_id"] = baseline_id
            if domain == "PRIOR_ROLE_T_MINUS_1":
                if records:
                    raise CmdContractError(
                        "SS2.14:PRIOR_ROLE_T_MINUS_1 baselines never "
                        "carry role records (baseline_records == ()); "
                        "the shared role baseline lives only on "
                        "SAME_DAY_ROLE_AS_OF_T")
                if kind == "CONSTRUCTED_RECORDS":
                    raise CmdContractError(
                        "SS2.14:PRIOR_ROLE_T_MINUS_1 must not use "
                        "CONSTRUCTED_RECORDS (single role-baseline "
                        "landing rule)")
                if kind == "DERIVED_SHARED_BASELINE":
                    shared_ref = spec.get("shared_role_baseline_ref")
                    created_ref = baseline_ids[
                        "SAME_DAY_ROLE_AS_OF_T"]
                    if shared_ref is not None and \
                            shared_ref != created_ref:
                        raise CmdContractError(
                            "SS2.14:DERIVED_SHARED_BASELINE "
                            "shared_role_baseline_ref must equal the "
                            "SAME_DAY baseline_id of this same "
                            "initialization batch (or an already "
                            "committed SAME_DAY baseline); a caller-"
                            "invented id is refused")
                    # SS2.14: the shared ref binds the SAME_DAY
                    # baseline included in this same manifest -- its
                    # real baseline_id, minted in this batch, never
                    # a caller-fabricated string.
                    payload["shared_role_baseline_ref"] = created_ref
            row = {
                "baseline_id": baseline_id,
                "environment_binding_digest": binding.binding_digest,
                "snapshot_domain": domain,
                "baseline_kind": kind,
                "baseline_payload": payload,
                "snapshot_version": f"{domain}:v0-baseline",
                "created_at": _now(),
                "baseline_digest": sha256_hex(canonical_encode(
                    _tuplify(payload))),
            }
            store.insert_row("initialization_baseline", row)
            init_section = _initialization_section(
                domain, headed_records,
                registry_records=list(
                    headed_records_by_domain.get(
                        "REGISTRY_LIVE_IDENTITY",
                        domain_specs["REGISTRY_LIVE_IDENTITY"].get(
                            "records") or [])),
                shared_role_records=list(
                    headed_records_by_domain.get(
                        "SAME_DAY_ROLE_AS_OF_T",
                        domain_specs["SAME_DAY_ROLE_AS_OF_T"].get(
                            "records") or [])),
                prev_trade_date=calendar_day[1],
                business_date=trade_date)
            version_out, _digest, _env = _produce_snapshot(
                store, binding, domain=domain, records=headed_records,
                section=init_section,
                trade_date=trade_date,
                ledger_as_of=ledger_as_of,
                command_id=initialization_manifest_id,
                production_kind="INITIALIZATION",
                authorization_refs=(initialization_manifest_id,))
            rows.append({**row, "snapshot_version_produced":
                         version_out})
        # SS5.0.3 / SS2.14: baseline active pool segments project
        # in the same transaction, maintenance-bound to the
        # initialization manifest + baseline.
        for record in headed_records_by_domain.get(
                "ACTIVE_POOL_T_MINUS_1", ()):
            qualification_key = _segment_key_string(record)
            _qk = record["qualification_key"]
            store.insert_row("active_pool_segment_projection", {
                "projection_id": _uid("proj"),
                "environment_binding_digest": binding.binding_digest,
                "qualification_segment_id":
                    record["qualification_segment_id"],
                "qualification_key": qualification_key,
                "stock_id": _qk["stock_id"],
                "domain_type": _qk["domain_type"],
                "domain_id": _qk["domain_id"],
                "path_id": _qk["path_id"],
                "identity_cycle_id": record.get("identity_cycle_id"),
                "scope_version_ref": record.get("scope_version_ref"),
                "entry_trade_date": record["entry_trade_date"],
                "segment_payload": record,
                "last_maintenance_ref": {
                    "kind": "INITIALIZATION_BASELINE",
                    "initialization_manifest_id":
                        initialization_manifest_id,
                    "baseline_id":
                        baseline_ids["ACTIVE_POOL_T_MINUS_1"]},
                "projected_at": _now(),
                "projection_digest": sha256_hex(canonical_encode(
                    _tuplify(record))),
            })
    return rows


# ---------------------------------------------------------------------------
# AC-06 dual-shape post-commit readback (SS7.10).  Runs AFTER the main
# transaction commits, in its own transaction, re-reading the
# persisted sections from the store.
# ---------------------------------------------------------------------------


def _readback_row(record, *, result_set_ref):
    return {
        "readback_id": _uid("rbk"),
        "command_id": record["command_id"],
        "environment_binding_digest": record[
            "environment_binding_digest"],
        "readback_kind": record["readback_kind"],
        "snapshot_domain": record["snapshot_domain"],
        "result_set_ref": result_set_ref,
        "readback_status": record["readback_status"],
        "verified_ledger_event_refs":
            list(record["verified_ledger_event_refs"]),
        "reduction_preview_digest":
            record["reduction_preview_digest"],
        "cmd_applied_at": record["cmd_applied_at"],
        "readback_payload": {
            "readback_kind": record["readback_kind"],
            "readback_status": record["readback_status"],
            "snapshot_domain": record["snapshot_domain"],
            "snapshot_domains": list(record["snapshot_domains"]),
            "snapshot_refs": [list(r) for r in
                              record["snapshot_refs"]],
            "mismatched_domains":
                list(record["mismatched_domains"]),
            "leg_marker": record.get("leg_marker"),
            "formal_verification_status":
                record.get("formal_verification_status"),
            "diagnostics": list(record.get("diagnostics") or ()),
        },
        "readback_digest": record["readback_digest"],
    }


def _full_reduction_preview_digest(store, binding_digest,
                                   watermark) -> str:
    """AC-06 reduction preview digest over the FULL reduction at a
    watermark (fix round 2 group 4): every initialization baseline
    (domain + baseline_digest), every persisted domain event at or
    before the watermark -- id, command, domain, object key, kind,
    mutation and the FULL event body -- and every snapshot envelope
    produced at or before the watermark (domain, version,
    content_digest).  Tampering with any event body moves this
    digest.  The apply stage stores its value in the applied
    receipt as the independent expectation; the readback recomputes
    it from persisted rows and compares -- the two computations
    share this one function and no other input."""
    parts = []
    for row in store.fetch_rows(
            "initialization_baseline",
            {"environment_binding_digest": binding_digest}):
        # Fix round 3 item 6: bind the baseline PAYLOAD itself,
        # not only the baseline_digest column -- a tamper that
        # rewrites baseline_payload while leaving the digest
        # column untouched must move this preview.
        parts.append(("BASELINE", row["snapshot_domain"],
                      row["baseline_digest"],
                      _spec_norm(row["baseline_payload"])))
    events = store.fetch_rows(
        "domain_event_ledger",
        {"environment_binding_digest": binding_digest})
    for row in sorted(
            (r for r in events if r["cmd_applied_at"] <= watermark),
            key=lambda r: (r["cmd_applied_at"],
                           r["domain_event_id"])):
        parts.append((
            "EVENT", row["domain_event_id"], row["command_id"],
            row["snapshot_domain"], _spec_norm(row["object_key"]),
            row["event_kind"], row["event_mutation_kind"],
            _spec_norm(row["event_body"]),
            row["cmd_applied_at"].isoformat()))
    watermark_iso = watermark.isoformat()
    for row in store.fetch_rows(
            "formal_history_snapshot",
            {"environment_binding_digest": binding_digest}):
        envelope = row["snapshot"]
        if envelope.get("ledger_as_of") and \
                envelope["ledger_as_of"] <= watermark_iso:
            # Fix round 3 item 6: bind the full envelope body,
            # not only the content_digest column -- a tamper
            # that rewrites the envelope's records while leaving
            # the column untouched must move this preview.
            parts.append(("SNAPSHOT", row["snapshot_domain"],
                          row["snapshot_version"],
                          row["content_digest"],
                          _spec_norm(envelope)))
    parts.sort(key=lambda p: canonical_encode(_spec_norm(p)))
    return sha256_hex(canonical_encode(tuple(parts)))


def _build_readback_records(service, *, outcome) -> list:
    """SS7.10 dual-shape verification from PERSISTED rows only
    (slice-2 fix round item 7): receipt, CommandLedger and
    PublicationSet are re-read from the store; snapshot domains are
    verified per-domain against envelope + registry + recomputation;
    the LEDGER_ONLY shape re-derives its event refs from the
    PublicationSet and the full ledger reduction at the receipt
    watermark -- nothing is taken from the in-memory outcome beyond
    the receipt id."""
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
    pubset = store.fetch_one(
        "publication_set",
        {"publication_set_id": receipt["publication_set_ref"]})
    if pubset is None:
        raise CmdContractError(
            "AC-06 readback: the PublicationSet is missing after "
            "commit")
    pub_payload = pubset["row_payload"]
    produced_refs = [tuple(r) for r in
                     pub_payload["produced_snapshot_refs"]]
    pub_event_refs = list(pub_payload["ledger_event_refs"])
    result_set_ref = pubset["publication_set_id"]
    command_kind = ledger_row["command_kind"]
    watermark = receipt["cmd_applied_at"]
    records = []
    if produced_refs:
        for domain, version in produced_refs:
            stored = store.fetch_one(
                "formal_history_snapshot",
                {"environment_binding_digest": binding.binding_digest,
                 "snapshot_domain": domain,
                 "snapshot_version": version})
            if stored is None:
                raise CmdContractError(
                    f"AC-06 readback: persisted snapshot {domain} "
                    f"{version} missing after commit")
            registry_row = store.fetch_one(
                "snapshot_version_registry",
                {"environment_binding_digest": binding.binding_digest,
                 "snapshot_domain": domain,
                 "snapshot_version": version})
            if registry_row is None:
                raise CmdContractError(
                    f"AC-06 readback: registry row {domain} "
                    f"{version} missing after commit")
            envelope = stored["snapshot"]
            recomputed = _envelope_digest(envelope)
            # Fix round 2 group 4: the production-registration leg
            # (the row must exist for this command, and its
            # production_digest must recompute from (command_id,
            # domain, version, content_digest)) and the companion
            # binding leg (every envelope companion ref must be
            # bound by exactly one persisted CompanionBindingRecord
            # of this command whose counterpart digest equals the
            # companion envelope's stored content_digest).
            prod_rows = store.fetch_rows(
                "snapshot_production_registration",
                {"environment_binding_digest": binding.binding_digest,
                 "snapshot_domain": domain,
                 "snapshot_version": version,
                 "production_kind": "COMMAND"})
            production_digest_value = None
            if len(prod_rows) == 1 and \
                    prod_rows[0]["command_id"] == receipt["command_id"] and \
                    prod_rows[0]["production_digest"] == sha256_hex(
                        canonical_encode((
                            receipt["command_id"], domain, version,
                            stored["content_digest"]))):
                production_digest_value = stored["content_digest"]
            ledger_bindings = [
                tuple(b) for b in
                (ledger_row["row_payload"].get("companion_bindings")
                 or [])]
            companion_ok = True
            for ref in envelope.get("companion_snapshot_refs") or ():
                c_domain = ref["domain"]
                c_version = ref["snapshot_version"]
                c_stored = store.fetch_one(
                    "formal_history_snapshot",
                    {"environment_binding_digest":
                     binding.binding_digest,
                     "snapshot_domain": c_domain,
                     "snapshot_version": c_version})
                matches = [
                    b for b in ledger_bindings
                    if b[0] == c_domain and b[4] == c_version]
                if c_stored is None or len(matches) != 1 or \
                        matches[0][5] != c_stored["content_digest"] or \
                        matches[0][7] != ledger_row["approval_ref"]:
                    companion_ok = False
            record = build_readback_record(
                command_id=receipt["command_id"],
                command_kind=command_kind,
                produced_snapshot_domains=(domain,),
                snapshot_digests={domain: stored["content_digest"]},
                recomputed_digests={domain: recomputed},
                registry_digests={
                    domain: registry_row.get("content_digest")},
                envelope_field_digests={
                    domain: envelope.get("content_digest")},
                production_digests={
                    domain: production_digest_value},
                companion_bindings_verified={domain: companion_ok},
                snapshot_refs=((domain, version),),
                result_set_ref=result_set_ref,
                snapshot_domain=domain,
                ledger_event_refs=tuple(pub_event_refs),
                reduction_preview_digest=None,
                cmd_applied_at=watermark)
            record["environment_binding_digest"] = \
                binding.binding_digest
            record["diagnostics"] = ()
            records.append(record)
        # Fix round 2 group 4: every SNAPSHOT record also carries
        # the full-reduction preview digest at the receipt
        # watermark, compared against the independent expectation
        # stored in the receipt at apply time; an event-body
        # tamper anywhere at or before the watermark turns every
        # record of the command BLOCKED.
        expected_preview = (receipt["row_payload"] or {}).get(
            "reduction_preview_digest")
        recomputed_preview = _full_reduction_preview_digest(
            store, binding.binding_digest, watermark)
        for record in records:
            record["reduction_preview_digest"] = recomputed_preview
            if expected_preview is None or \
                    recomputed_preview != expected_preview:
                record["readback_status"] = "BLOCKED"
                record["diagnostics"] = tuple(record["diagnostics"]) + (
                    "REDUCTION_PREVIEW_DIVERGENCE:full-reduction "
                    "preview digest at the receipt watermark does "
                    "not equal the expectation stored in the "
                    "applied receipt (event body or baseline "
                    "tamper, or a missing expectation)",)
                record["readback_digest"] = sha256_hex(
                    canonical_encode((
                        record["command_id"], record["command_kind"],
                        record["readback_kind"],
                        record["readback_status"],
                        record["snapshot_domains"],
                        record["snapshot_domain"],
                        record["snapshot_refs"],
                        record["result_set_ref"],
                        record["mismatched_domains"],
                        record["verified_ledger_event_refs"],
                        record["reduction_preview_digest"],
                        record["cmd_applied_at"])))
        return records
    # LEDGER_ONLY_READBACK: verified_ledger_as_of is EXACTLY the
    # receipt watermark; the verified refs are the PublicationSet's
    # ledger_event_refs re-checked against the persisted domain
    # event ledger, and the reduction preview digest is recomputed
    # from the full ledger reduction at that watermark.
    command_events = store.fetch_rows(
        "domain_event_ledger",
        {"environment_binding_digest": binding.binding_digest,
         "command_id": receipt["command_id"]})
    command_event_ids = [
        r["domain_event_id"] for r in sorted(
            command_events,
            key=lambda r: (r["cmd_applied_at"], r["domain_event_id"]))]
    all_events = store.fetch_rows(
        "domain_event_ledger",
        {"environment_binding_digest": binding.binding_digest})
    reduced_ids = [
        r["domain_event_id"] for r in sorted(
            (r for r in all_events
             if r["cmd_applied_at"] <= watermark),
            key=lambda r: (r["cmd_applied_at"], r["domain_event_id"]))]
    # Fix round 2 group 4: the preview digest is the FULL
    # reduction digest (baselines + full event bodies + snapshot
    # envelopes at the watermark), compared against the
    # independent expectation stored in the applied receipt --
    # an event-body tamper is a divergence, not a pass.
    preview_digest = _full_reduction_preview_digest(
        store, binding.binding_digest, watermark)
    expected_preview = (receipt["row_payload"] or {}).get(
        "reduction_preview_digest")
    preview_ok = expected_preview is not None and \
        preview_digest == expected_preview
    refs_verified = bool(pub_event_refs) and         sorted(pub_event_refs) == sorted(command_event_ids) and         all(ref in reduced_ids for ref in pub_event_refs)
    diagnostics = []
    latest = store.fetch_rows(
        "command_ledger",
        {"environment_binding_digest": binding.binding_digest})
    t_latest = max((r["cmd_applied_at"] for r in latest),
                   default=None)
    projection_ok = True
    if t_latest is not None and watermark == t_latest:
        state = _reduce(store, binding.binding_digest)
        active = _active_pool_segments(state)
        projections = store.fetch_rows(
            "active_pool_segment_projection",
            {"environment_binding_digest": binding.binding_digest})
        expected_keys = {
            (s["qualification_segment_id"], _segment_key_string(s))
            for s in active}
        actual_keys = {
            (p["qualification_segment_id"], p["qualification_key"])
            for p in projections}
        if expected_keys != actual_keys:
            projection_ok = False
            diagnostics.append(
                "PROJECTION_DIVERGENCE:projection rows do not "
                "exactly match the reduced active pool segments")
    else:
        diagnostics.append(
            "PROJECTION_CHECK_SKIPPED_SUPERSEDED_BY_NEWER_LEDGER_"
            "WATERMARK")
    record = build_readback_record(
        command_id=receipt["command_id"],
        command_kind=command_kind,
        produced_snapshot_domains=(),
        snapshot_digests={}, recomputed_digests={},
        ledger_event_refs=tuple(pub_event_refs),
        reduction_preview_digest=preview_digest,
        result_set_ref=result_set_ref,
        snapshot_domain=None,
        cmd_applied_at=watermark)
    if not refs_verified or not projection_ok or not preview_ok:
        record["readback_status"] = "BLOCKED"
        if not refs_verified:
            diagnostics.append(
                "LEDGER_EVENT_REFS_DIVERGENCE:PublicationSet refs "
                "do not exactly match the persisted command ledger "
                "events at the receipt watermark")
        if not preview_ok:
            diagnostics.append(
                "REDUCTION_PREVIEW_DIVERGENCE:full-reduction "
                "preview digest at the receipt watermark does "
                "not equal the expectation stored in the "
                "applied receipt (event body or baseline "
                "tamper, or a missing expectation)")
        record["readback_digest"] = sha256_hex(canonical_encode((
            record["command_id"], record["command_kind"],
            record["readback_kind"], record["readback_status"],
            record["snapshot_domains"], record["snapshot_domain"],
            record["snapshot_refs"], record["result_set_ref"],
            record["mismatched_domains"],
            record["verified_ledger_event_refs"],
            record["reduction_preview_digest"],
            record["cmd_applied_at"])))
    record["environment_binding_digest"] = binding.binding_digest
    record["diagnostics"] = tuple(diagnostics)
    return [record]


def produce_readback_records(service, *, outcome) -> list:
    """AC-06 / SS7.10 post-commit readback with closure (fix round
    item 7): a verification failure never rolls back committed
    history and never vanishes -- the failure itself is persisted
    as a FAILED readback record in its own transaction; only when
    even that record cannot be persisted does the error propagate."""
    store = service._store
    binding = service._binding
    known_command_id = outcome.get("command_id")
    known_applied_at = outcome.get("cmd_applied_at")
    if known_command_id is None and outcome.get("receipt_id"):
        receipt_row = store.fetch_one(
            "applied_command_receipt",
            {"receipt_id": outcome["receipt_id"]})
        if receipt_row is not None:
            known_command_id = receipt_row["command_id"]
            known_applied_at = receipt_row["cmd_applied_at"]
    try:
        records = _build_readback_records(service, outcome=outcome)
    except Exception as exc:  # noqa: BLE001 - closure must catch all
        failed = {
            "command_id": known_command_id or "unknown",
            "command_kind": outcome.get("command_kind") or "UNKNOWN",
            "readback_kind": "SNAPSHOT_READBACK"
            if outcome.get("produced_snapshot_refs")
            else "LEDGER_ONLY_READBACK",
            "readback_status": "FAILED",
            "snapshot_domain": None,
            "snapshot_domains": (),
            "snapshot_refs": (),
            "result_set_ref": outcome.get("publication_set_id"),
            "mismatched_domains": (),
            "verified_ledger_event_refs": (),
            "reduction_preview_digest": None,
            "cmd_applied_at": known_applied_at,
            "environment_binding_digest": binding.binding_digest,
            "leg_marker": "PRODUCED_OUTPUT_LEG",
            "formal_verification_status": "NOT_RUN",
            "diagnostics": (
                f"READBACK_BUILD_FAILED:{type(exc).__name__}:{exc}",),
        }
        failed["readback_digest"] = sha256_hex(canonical_encode((
            failed["command_id"], failed["readback_kind"],
            failed["readback_status"], str(failed["diagnostics"]))))
        records = [failed]
    rows = [_readback_row(r, result_set_ref=r["result_set_ref"])
            for r in records]
    with store.transaction():
        for row in rows:
            store.insert_row("post_commit_readback_record", row)
    return records
