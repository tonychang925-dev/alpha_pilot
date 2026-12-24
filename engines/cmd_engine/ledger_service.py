"""CMD slice-1 four-stage chain service (proposal / review / approval /
effect skeleton) over the isolated ledger store.

依据: AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1 (frozen 5ef924b0) SS3.1/SS3.3/
SS3.4/SS3.5/SS3.6/SS3.9/SS3.10/SS3.13/SS4.5/SS5.3/SS5.4/SS5.5/SS7.3/
SS8.2/SS10.x and AP-PHASE1A-CMD-CONTRACT-v0.1 (906332aa).

PM pre-review 7834003580 (M1-M8) repair pass, 2026-12-18:
- Every entry verifies the actor against TrustedIdentityRegistration
  first (a forged dict cannot impersonate a registered identity, M8).
- Proposal registration resolves the SS3.5 source map mechanically and
  rejects unlisted combinations; CHANGE_SCOPE has no proposal /
  enqueue / draft path at all (UB-09), and the REVOKE_MAINLINE /
  DELIST_MAINLINE probe drafts are refused at review-confirm, approve
  (both decisions) and execute -- the four frozen entries -- without
  ever writing an OwnerApprovalRecord (M1/M2).
- draft_digest IS the 27-key CMD-COMMAND-DIGEST-v1 command_digest
  (SS3.1.1); submission idempotency is keyed by
  (submitter_principal_id, submission_idempotency_key) (M3).
- Execution follows the SS4.5 / SS3.13 order: identity -> foreign-digest
  refusal -> terminal / APPLIED short-circuit -> COMMIT_UNKNOWN /
  APPLYING residue forces SS7.11 reconciliation (no new attempt) ->
  queue-state re-check on the new-write path only -> digest equality ->
  CAS predicate with guard domains mechanically derived from the draft
  (no caller-supplied guard set exists).  There is no domain-executor
  callback: slice 1 has no executor and the write-set stage fails
  closed before any attempt is registered (M4/M6).
- Deterministic rejections are finalised by CMD_FAILURE_AUDITOR in one
  transaction under the SS5.5 environment single lock: failure audit ->
  attempt result event -> COMMAND_BLOCKED_TERMINAL queue event (M6).
- ESTABLISH_MAINLINE / RESTART_MAINLINE approval and execution are
  hard-gated until the slice-2 Root grid lands (issue #15 ruling,
  self-report item 2).
- Group drafts are not constructible in slice 1 (SS3.2 assembly is a
  later slice): any group-shaped draft field fails closed at draft
  registration, so a half-built group can never reach approval (M8).

PM second-review repair pass, 2026-12-18 (issue #15 comments 7835232002
/ 7835255873 / 7835315400; the execution list is the 32 items plus
supplements S1-S4 of the clarification comment, which governs all
conflicts):
- SS3.5 source kinds are the frozen four (SYSTEM / MANUAL / OP_OPINION
  / ANALYST_R2_PROMOTION); OP_OPINION registers an opinion only and is
  refused at enqueue, ANALYST_R2_PROMOTION registration fails closed,
  and source-class refusals at register_proposal / enqueue /
  register_draft all leave an ADMISSION_REJECTION audit row (S1).
- Execution step 2 also compares the approval record and every owner
  decision event; step 3 derives attempt state from ALL result events
  (residue outranks terminal replay), closes APPLYING residue on the
  APPLIED and withdrawn paths, and treats ledger-XOR-receipt as a
  partial-object reconciliation case, never as APPLIED.
- approve / enqueue / submit_review / register_draft take the SS5.5
  environment single lock inside their write transactions and re-check
  state inside the lock; the execute CAS stage (predicate, attempt
  registration, auditor finalisation, requeue) runs as ONE locked
  transaction with environment-filtered ledger reads (S4).
- CommandAttempt / CommandAttemptResultEvent use the SS7.4.1
  registered digest key sets and frozen field names; result events
  enforce the SS3.4 status / termination / audit-ref / receipt /
  recorded-by pairing table at the write entry.

PM third-review repair pass, 2026-12-18 (issue #15 comment 7836382395;
26 round-2 items stand as truly repaired and are untouched; only the
10 residuals below were open):
- EXIT_POOL_QUALIFICATION carries the same qualification_domain dual
  check as admission: any value other than MAINLINE (None and garbage
  included) is refused in resolve_proposal_source (item 2).
- The probe-draft fixed matrix shape now also pins
  expected_coverage_enumeration = UNKNOWN and the full command-path
  readback context field by field (item 4).
- SS3.13 step 2 verifies the ledger / receipt identity fields
  (command_id / approval_ref / environment) in full and treats a
  missing command_digest as a refusal, never a skip (item 14); the
  APPLIED residue closure runs inside the environment lock and is
  recorded by each attempt's ORIGINAL executor, with uniqueness
  collisions resolving to the APPLIED replay (item 15); step 3 scans
  ALL attempts for consistency violations before any terminal replay
  (item 16).
- parent_ledger_as_of is type- and awareness-validated inside the
  CAS stage and an invalid value receives the deterministic-rejection
  finalisation instead of a bare TypeError / ValueError; the CAS and
  deterministic-rejection stages re-verify the decisive state
  (queue state, approval not withdrawn, no governing prior attempt)
  inside the environment lock before registering an attempt
  (item 18).
- register_identity runs its registrar gate BEFORE any replay return
  (replay is allowed to the registrar or the row's own principal) and
  its check-then-write, like revoke_identity's, runs under the
  environment lock with a UNIQUE backstop on the revocation table
  (item 26).
- register_proposal cross-checks exact_key.producer_module_or_source
  against producer_module under the SS10.2 fixed mapping; the
  OP_OPINION shape is fixed as unregistrable through an exact key
  because the SS10.2 five-value set has no AI_OP (item 29).
  [SUPERSEDED by the round-4 PM ruling below: AI_OP joins the set
  and the opinion registration port is restored.]
- Source-class refusal audits now also cover register_manual_proposal
  (kind outside the frozen six), the enqueue resolved-kind mismatch,
  and the register_draft resolved-kind mismatch (detected before the
  write transaction opens, since an in-transaction audit would roll
  back) (S1).
- execute() verifies the read-back approved_command_item_id equals
  command_id before deriving the execution key (S2).

PM fourth-review repair pass, 2026-12-18 (issue #15 comments
7836895873 -- the 12 groups -- and 7837133347, which governs: of the
12 groups only group 2 stood as fully repaired; the other 11 are
closed here):
- Group 1 (identity): environment_scope is pinned to the service
  binding_digest; replays return a
  REDACTED row (no identity_registration_id) on both the main path
  and the uniqueness-conflict exit, which re-runs the registrar gate;
  replay of a REVOKED row is refused outright (supplement, comment
  7837369544); revoke_identity verifies the revoker INSIDE the lock
  and checks the target's scope; a non-dict registrar is a contract
  error, not an AttributeError.  [The round-4 claim that the pinned
  binding_digest is itself the bootstrap's external anchor is
  SUPERSEDED by the round-5 ruling below: a pinned scope prevents
  choosing an arbitrary scope but does not authenticate the first
  registrant.]
- Group 3 (matrices): _check_draft_form validates BOTH matrices
  (tuple/list, length >= 1, every entry through
  validate_review_matrix_entry) for all three draft forms before
  form dispatch; the probe fixed shape layers on top.
- Group 4 (result-event pairings): FAILED requires
  failure_audit_ref; every non-SUCCEEDED status requires
  receipt_ref None; COMMIT_UNKNOWN requires failure_audit_ref None.
- Group 5 (execution objects): command_ledger.command_digest and
  owner_approval_record.approved_command_item_id are NOT NULL in
  fresh schemas (preserved r1-r6 schemas keep their DDL; the service
  checks stay as defence in depth); step 2 also identity-checks
  decision events and key-checks EVERY attempt registered under the
  command_id; _register_attempt re-verifies
  approved_command_item_id == command_id.
- Group 6 (locked re-verification): _recheck_decisive_state_in_lock
  re-reads the approval (decision / digest / item / review binding)
  and re-scans ledger / receipt under the key; the step-3
  consistency scan (dual-terminal, SUCCEEDED-without-ledger,
  FAILED-without-evidence) runs BEFORE the APPLIED / withdrawn /
  NOT_APPROVED replay branches; attempt derivation is deterministic
  ((attempt_started_at, attempt_id) and (finished_at,
  attempt_result_event_id) orderings, multi-status terminal sets are
  consistency violations); the APPLIED and withdrawn residue
  closures re-derive inside the lock and never silently skip an
  in-lock COMMIT_UNKNOWN; approve's raced return re-checks
  withdrawal and queue state; a known-prior violation receives the
  audited KNOWN_PRIOR_VIOLATION finalisation, a MISSING
  parent_ledger_as_of receives an ADMISSION_REJECTION audit plus a
  contract error (no terminal burn, withdrawal stays possible)
  [SUPERSEDED by the round-5 ruling below: SS3.1 fixes
  parent_ledger_as_of non-nullable and SS3.9.3's recoverable list
  does not cover a missing parent, so the missing case is a
  deterministic guard violation and finalises terminally], and
  register_draft refuses a non-datetime or naive
  parent_ledger_as_of at the entry.
- Group 8 (strict types): evidence refs at register_manual_proposal
  and submit_review pass _strict_refs (tuple/list of non-empty
  strings); register_draft strictly types in_group_dependency_refs,
  refuses a non-None catchup_plan_ref as group-shaped, and requires
  catchup_locked to be a strict bool.
- Group 9 (exact key / MANUAL / OP): AI_OP joins the
  ExactProposalKey producer closed set and the OP_OPINION
  registration port is restored per the PM ruling (frozen Contract
  permission table row 1) -- it resolves to no command kind and is
  refused at enqueue; a MANUAL registration references and consumes
  the specific ManualProposal named by pinned_version_ref
  (= manual_proposal_id) with kind / proposer / payload-digest /
  physical-subject checks; the store's unique index covers the
  whole exact_proposal_key JSONB value and a shape CHECK rejects
  malformed keys on fresh schemas, while the service shape-checks
  every stored key it reads.
- Group 10 (enqueue roots): parts' canonical_member_root_ids must
  equal root_identity_refs (single Root source, strictly typed);
  the Root-intersection conflict check also covers the
  theme-exists branch; a themeless conflict generation replays
  idempotently; sibling diagnostics support theme_id NULL (the
  store renders a None filter as IS NULL).
- Group 11 (S1 audits): register_draft audits OP_OPINION and
  source-blocked refusals before any digest validation;
  register_proposal audits an out-of-set source_kind (verified
  principal when possible, the unauthenticated-subject convention
  otherwise), a MANUAL binding failure, and an exact-key reuse
  mismatch.

PM fifth-review repair pass, 2026-12-18 (issue #15 comment
7838017353, which governs; groups 3 and 4 of the 12-group list stand
as closed by round 4 and are untouched):
- Ruling 1 (group 1 bootstrap): the round-4 "scope pinned to
  binding_digest is the anchor" position is REJECTED.  SS4.4.2's
  only legal bootstrap is the one-time deployment superuser seeding
  the first CMD_IDENTITY_REGISTRAR row from deployment DDL (the
  full RLS / per-principal login-role anchor is slice 3).  The
  service-layer bootstrap branch is deleted: with an EMPTY scope,
  register_identity refuses unconditionally, and the first registrar
  row may only appear by a deployment / probe setup seed insert.
- Ruling 2 (group 6 parent): SS3.1 fixes parent_ledger_as_of
  non-nullable; register_draft refuses parent=None at the entry
  (same gate as a string or naive value), and an execute-side
  missing parent (a planted row) receives the INVALID_PARENT-style
  audited terminal finalisation under failure_code
  PARENT_LEDGER_AS_OF_MISSING instead of the round-4
  ADMISSION_REJECTION disposition.
- Group 1 residual: verify_identity is no longer a public
  full-row oracle -- the registry lookup is private
  (_verify_identity_row), used only by the verified entry paths;
  the probe's revocation check goes through _verify.
- Group 5: SS3.13 step 2 identity-checks command_attempt rows too
  (command_id / environment), with FOREIGN_OBJECT_REFUSAL audits;
  a foreign attempt can no longer surface as a bare in-lock error.
- Group 6 close-out: the step-3 consistency scan also covers
  BLOCKED + ledger, BLOCKED (non-withdrawn closure) + withdrawal,
  APPLIED objects + withdrawal, NOT_APPROVED + any attempt, and
  ledger / receipt rows registered under a different key; the
  in-lock recheck rescans ALL attempts of the command plus ledger /
  receipt by command_id and compares the approval's command_id /
  environment; the APPLIED residue closure re-verifies digest /
  approval_ref / environment / receipt command_id in-lock, and its
  uniqueness-conflict replay verifies the closed pair's identity;
  the withdrawn residue closure re-verifies the withdrawal event
  and the absence of ledger / receipt inside the lock, and a
  uniqueness collision there is verified, never bare-passed.
- Group 6/8 types: known_prior_command_refs /
  prior_applied_dependency_refs / direct_ruling_basis_refs pass a
  strict refs shape check at registration (no string char-set
  explosion, no bare TypeError); the CAS stage treats a malformed
  refs shape or an untyped / naive prior cmd_applied_at as a
  KNOWN_PRIOR_VIOLATION finalisation backstop.
- Group 7: see cmd_postgres (PGPASSWORD / PGPASSFILE pinning,
  connect-time environment recheck, explicit passfile parameter).
- Group 9: the MANUAL consumption check and the registration
  insert run inside ONE environment-lock transaction (with the
  store's partial unique index as physical backstop); the stored
  key shape CHECK pins EXACTLY three components; ExactProposalKey
  components are strict non-empty strings; proposal_version is a
  strict int at registration and in the reuse comparison.
- Group 10: enqueue replay paths compare this call's Root set /
  subject / digest before replaying -- the theme-exists replay
  checks the theme's registered Root set, the themeless replay
  requires a matching proposal_digest AND a fresh ROOT_CONFLICT
  scan, and neither replay is unconditional; queue-version /
  sibling / prior-version reads are environment-filtered; subject
  part types are checked before the subject key is built.
- Group 11: register_proposal's adjacent refusal exits (non-key
  exact_key argument, unhashable / non-str proposal_kind,
  producer_module or source_kind, malformed stored key,
  unresolvable uniqueness conflict) are type-checked and audited;
  submit_review refuses OP_OPINION / source-blocked / CHANGE_SCOPE
  proposals with an audit (a planted queue version can no longer
  harvest an ANALYST_CONFIRMED).
- Group 12: every probe negative step asserts its rejection
  message substring; step counts are reported by the AST / runtime
  count (the round-4 receipt's 89 was overcounted by 1: the r9 run
  carried 88 results / 87 unique labels).

PM seventh-review repair pass, 2026-12-18 (issue #15 comments
7840228757 -- the 7 items -- and 7840250862, the 5-item supplement,
which together govern):
- Item 1: the step-3 scan reads attempt_termination_kind (rounds
  1-6 read a non-existent termination_kind field, so a legal
  WITHDRAWN_BEFORE_COMMIT closure replayed as a consistency
  violation and idempotent withdrawn replay was broken); the scan
  also covers the NOT_APPROVED + withdrawal pair with no attempts.
- Item 2: the APPLIED residue closure re-checks withdrawal events
  on BOTH axes and every locked attempt's terminal kind inside the
  lock (rounds 1-6 refused only COMMIT_UNKNOWN and skipped the
  rest, so a planted withdrawal / BLOCKED closed the APPLIED
  replay); the uniqueness-conflict exit re-checks the attempt set.
- Item 3: identity verification is pinned -- registration rows must
  carry THIS environment scope and the EXPECTED role for the slot
  (CMD_EXECUTOR for an attempt's executor, CMD_FAILURE_AUDITOR for
  FAILED evidence and for BLOCKED / FAILED recorded_by);
  _verify_terminal_attempt also binds the terminal row to its
  attempt (command / key / executor / group fields), verifies the
  recorded_by registration, and re-checks the SS3.4
  status / termination / audit-ref / receipt pairing; FAILED
  evidence rows are binding- / environment- / digest-verified
  (_verify_failed_evidence).
- Item 4: terminal attempts and FAILED evidence first seen INSIDE
  the lock (withdrawn closure, APPLIED closure, decisive recheck)
  pass the same verification before they are consumed.
- Item 5: the command_id-axis withdrawal scan is synced into the
  decisive recheck, the APPLIED lock and both conflict exits
  (rounds 1-6 ran it only in the step-3 pre-scan).
- Item 6: group_member_subject_keys elements are str / tuple only
  at enqueue (a list element escaped as a bare TypeError from
  set() in the subject key); scalar subject parts are non-empty
  strings and group element tuples are non-empty.
- Item 7: probe evidence -- planted CHANGE_SCOPE registration at
  submit_review, the new subject-part negatives, the themeless
  empty-Root REPLAY branch (not the front gate), and BLOCKED
  replay redaction.
- Supplement 1: step 3 scans ledger / receipt on the approval_ref
  axis (an APPLIED object planted under this approval with a
  foreign command / key was invisible to the key and command_id
  axes and could be masked by a terminal replay).
- Supplement 2: the MANUAL consumption scan shape-checks every
  stored exact_proposal_key with the same three-component shape
  as the lookup and raises _MalformedStoredKeyError (a non-dict
  stored key escaped as a bare AttributeError no handler caught).
- Supplement 3: the root_identity_refs strict shape check runs
  BEFORE the ESTABLISH empty-Root check (root_identity_refs=123
  raised a bare TypeError from tuple() at the empty check).
- Supplement 4: subject_key_parts keys must all be strings before
  the parts are splatted into review_subject_key (an int key
  escaped as a bare TypeError: keywords must be strings).
- Supplement 5: subject components are normalised before they
  enter the key (role_type to its string value, group elements to
  tuples, None-tolerant member sort) -- see cmd contracts.

PM eighth-review repair pass, 2026-12-19 (issue #15 comment
7857299069, the 6 items, which govern):
- Item 1: the approval_ref-axis ledger / receipt scan is synced
  into the five fallback legs that previously rescanned only the
  key and command_id axes -- the APPLIED lock interior and its
  uniqueness-conflict exit, the withdrawn lock interior and its
  conflict exit, and the decisive recheck (_check_approval_axis).
- Item 2: the attempt set at those same lock / conflict legs and
  at the decisive recheck is fetched on the command_id AND
  execution-key axes (deduplicated) and every row is bound to
  this command (command_id / key / environment / command_digest)
  before it is consumed (_attempts_bound); a key-axis attempt
  naming a foreign command, or a command-axis attempt carrying a
  foreign key / environment / digest, refuses the leg instead of
  being closed over or serving as a retryable predecessor.
- Item 3: the withdrawn conflict exit verifies FAILED evidence
  in full via _verify_failed_evidence (it previously checked
  only the evidence principal).
- Item 4: _verify_failed_evidence also checks attempt_kind and
  failure_outcome, and -- when the caller supplies the terminal
  row -- binds failed_audit_id to the terminal's
  failure_audit_ref and the evidence principal trio to the
  terminal's recorded_by trio; _verify_terminal_attempt binds a
  BLOCKED / FAILED terminal's failure_audit_ref to a real
  evidence row (existence / attempt / command / environment /
  principal trio) instead of accepting any non-empty string.
- Item 5: a SUCCEEDED terminal's recorded_by must equal the
  attempt executor's full trio (principal_id / kind / identity
  ref, not principal_id alone), and its receipt_ref must resolve
  to a real AppliedCommandReceipt row bound to this command and
  execution key (not merely be non-empty).

PM ninth-review repair pass, 2026-12-19 (issue #15 comments
7857898065 and correction 7857974564, which govern):
- Item 1 (of 7857898065, an APPLIED conflict-exit command_id-axis
  scan) was WITHDRAWN by the correction: command_ledger.command_id
  is the primary key and applied_command_receipt.command_id is
  UNIQUE, so the planted second row the item posited cannot
  exist; not implemented.
- Item 2: on the BLOCKED side, the binding leg in
  _verify_terminal_attempt additionally pins the bound audit
  row's attempt_kind to COMMAND_ATTEMPT, requires its
  failure_outcome to equal the terminal's status, and recomputes
  its audit_digest -- the item-4 binding above is no longer
  existence / attempt / command / environment / principal trio
  alone, and BLOCKED gains parity with the FAILED evidence leg
  (which has carried the same three checks since round 8).
- Item 3: probe steps r8h / r8i carry their FOREIGN_OBJECT_REFUSAL
  audit assertions (the round-8 receipt's "assertions complete"
  wording is corrected in the round-9 receipt); new probe steps
  r9a / r9b / r9c plant fully bound BLOCKED audit rows defective
  in exactly the kind / outcome / digest field.

Codex audit round 1 repair pass, 2026-12-19 (PR #21 comment
7858920024, forwarded and confirmed by PM dispatch, issue #15
comment 7858922838; both Majors):
- Major 1: prior_applied_dependency_refs are now RESOLVED at the
  CAS stage, not merely shape-checked.  SS3.1 line 1690 fixes the
  field's sole validation guard as "before execution, any ref not
  APPLIED is BLOCKED", so every referenced command is resolved
  inside the environment lock before the CAS predicate: a missing
  ledger row, a foreign-environment row, or a ledger row without
  an applied receipt in this environment receives the audited
  deterministic-rejection trio under the distinguishing failure
  code DEPENDENCY_NOT_APPLIED (detail_ref names the sub-case and
  the ref).  Rounds 5-10 let an unmet dependency fall through to
  the bare no-executor refusal or a misclassified CAS_CONFLICT.
  Registration keeps its shape-only check: the design pins the
  APPLIED guard to the pre-execution point, and a draft may
  legitimately be registered before its dependencies are applied.
- Major 2 is probe / integration-test side only (fresh HEAD-bound
  schema per integration run); no service behaviour changes.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from core.contracts.cmd import (
    APPROVAL_DECISIONS,
    APPROVAL_PURPOSE_KINDS,
    ATTEMPT_TERMINAL_STATUSES,
    AUDIT_ATTEMPT_KINDS,
    COMMAND_KINDS,
    DECISION_KINDS,
    ESTABLISH_RESTART_GATE,
    FAILURE_CLASSES,
    FAILURE_OUTCOMES,
    MANUAL_PROPOSAL_KINDS,
    PERMANENTLY_BLOCKED_KINDS,
    PRINCIPAL_KINDS,
    PROPOSAL_SOURCE_KINDS,
    QUEUE_EVENT_KINDS,
    REVIEW_DECISIONS,
    REVIEW_MODES,
    SLICE2_ROOT_GRID_LANDED,
    CmdContractError,
    EnvironmentBinding,
    ExactProposalKey,
    canonical_encode,
    derive_conflict_domains,
    derive_expected_effect_specs,
    derive_section54_row,
    derive_spec_derivation,
    digest_of,
    environment_lock_key,
    execution_idempotency_key,
    has_newer_conflicting_command,
    normalize_effect_specs,
    primary_held_diagnostic,
    require_sha256_hex,
    resolve_proposal_source,
    review_subject_key,
    sha256_hex,
    subject_key_digest,
    validate_review_matrix_entry,
    _closed,
    _domain_value,
)
from source_adapters.market.cmd_postgres import (
    CmdLedgerStore,
    CmdUniqueViolation,
)

_POOL_KINDS = frozenset({
    "ADMIT_POOL_QUALIFICATION", "EXIT_POOL_QUALIFICATION",
})
_PROBE_KINDS = frozenset({"REVOKE_MAINLINE", "DELIST_MAINLINE"})
_GATED_KINDS = frozenset({"ESTABLISH_MAINLINE", "RESTART_MAINLINE"})


class _ManualBindingFailure(CmdContractError):
    """Internal control flow (round-5 group 9): a MANUAL binding
    failure detected INSIDE the registration lock transaction.  The
    ADMISSION_REJECTION audit cannot be written inside that
    transaction (it would roll back with the refusal), so the
    failure list travels out and register_proposal audits and
    raises after the transaction closes.  It subclasses
    CmdContractError so the store's connection wrapper passes it
    through unwrapped (a plain Exception would be re-wrapped as a
    CmdStoreError and the marker would be lost)."""

    def __init__(self, failures):
        super().__init__("; ".join(failures))
        self.failures = failures


class _MalformedStoredKeyError(CmdContractError):
    """Structured determination (round-6 supplement item 4, comment
    7839640833): a stored exact_proposal_key that fails the SS10.2
    shape check.  Round 5's audited handlers recognised this case by
    matching the substring "malformed" in the error text; callers
    now isinstance-check this subclass instead."""


class _ProposalReuseMismatch(CmdContractError):
    """Internal control flow (round-5 group 9): an exact-key reuse
    mismatch detected inside the registration lock transaction;
    the audited re-check runs after the transaction closes."""

    def __init__(self, existing):
        super().__init__("exact-key reuse mismatch")
        self.existing = existing


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def _strict_refs(value, field_name: str) -> tuple:
    """Round-4 group 8: a refs argument must be a tuple / list whose
    every element is a non-empty str.

    Round 3 ran ``tuple(sorted(set(value)))`` directly: a plain string
    was silently exploded into a sorted set of its characters, an
    empty string or a None element passed, and an int / None argument
    escaped as a bare TypeError.  Type and element checks now run
    first and every violation is a CmdContractError.
    """
    if isinstance(value, str) or not isinstance(value, (tuple, list)):
        raise CmdContractError(
            f"{field_name} must be a tuple/list of non-empty string "
            f"refs, got {type(value).__name__} (SS3.5.1 / SS3.6)")
    for element in value:
        if not isinstance(element, str) or not element:
            raise CmdContractError(
                f"{field_name} elements must be non-empty strings, "
                f"got {element!r} (SS3.5.1 / SS3.6)")
    return tuple(sorted(set(value)))


def _check_refs_shape(value, field_name: str) -> None:
    """Round-5 group 6/8: shape-only refs validation for DRAFT
    fields.  Unlike _strict_refs this never transforms the value --
    a draft's caller-computed command_digest covers the fields
    exactly as supplied, so the entry may only REFUSE a malformed
    shape (a plain string about to be exploded into a character
    set, a non-sequence, an empty or non-str element, an int
    escaping as a bare TypeError downstream), never rewrite it."""
    if isinstance(value, str) or not isinstance(value, (tuple, list)):
        raise CmdContractError(
            f"{field_name} must be a tuple/list of non-empty string "
            f"refs, got {type(value).__name__} (SS3.1, round-5 "
            "group 6/8)")
    for element in value:
        if not isinstance(element, str) or not element:
            raise CmdContractError(
                f"{field_name} elements must be non-empty strings, "
                f"got {element!r} (SS3.1, round-5 group 6/8)")


def _persisted_theme_root_set(value) -> tuple:
    """Fix round 12 item 2: a PERSISTED theme Root set
    (queue_theme_registration.root_identity_refs) read by the
    enqueue conflict scan.  An EMPTY set is legal here -- a
    non-ESTABLISH enqueue registers its theme with no Roots --
    so the non-empty _root_id_tuple must NOT be reused; what
    fails closed is a value that is not a list / tuple of id
    strings at all: a bare string would unpack into one-letter
    roots (every intersection empty, ROOT_CONFLICT silently
    erased) and a non-string element is not a Root id.  The
    element discipline is _check_refs_shape, the same
    non-empty-string rule the enqueue entry applies to this
    call's own Root set.

    Fix round 13 correction (Mira #15 7869624138): None is
    refused too.  The round-12 version kept the historical
    empty-set reading of the bare ``or []`` for a missing /
    None field, but None has no legal persisted form: the
    column is jsonb NOT NULL yet a JSON 'null' does not
    violate it and fetches back as None, while the sole
    production writer always writes list(...) -- a legal
    empty set persists as [], never None.  A persisted None
    therefore only ever arrives as tampering or corruption,
    and reading it as () dissolved ROOT_CONFLICT exactly
    like the bare-string tamper; _check_refs_shape refuses
    it with a plain CmdContractError like every other
    malformed shape."""
    _check_refs_shape(
        value, "queue_theme_registration.root_identity_refs")
    return tuple(value)


def _redacted_identity_row(row: dict) -> dict:
    """Round-4 group 1: an identity REPLAY return never carries the
    row's identity_registration_id.  Round 3 gated the replay but
    still returned the full row, so a caller who passed the gate once
    (or replayed its own row) received the very credential _verify
    demands from every other actor.  First registrations return the
    full row (the registrant must learn its id); replays return the
    row with the id redacted and an explicit replay marker."""
    redacted = dict(row)
    redacted["identity_registration_id"] = None
    redacted["idempotent_replay"] = True
    return redacted


def _redacted_replay_row(row: dict) -> dict:
    """Round-6 supplement item 1 (comment 7839640833): an execute()
    REPLAY return never carries a verified identity ref.  The
    WITHDRAWN / NOT_APPROVED replays returned the approval /
    decision rows whole (owner_verified_identity_ref) and the
    APPLIED replay returned the original executor's
    executor_verified_identity_ref, so a caller in any of the three
    execution roles could harvest the material _verify demands from
    an OWNER_APPROVER / executor -- the group-1-supplement
    classification.  Every *_verified_identity_ref key is set to
    None on the returned copy; the stored row is untouched."""
    redacted = dict(row)
    for key in redacted:
        if key.endswith("_verified_identity_ref"):
            redacted[key] = None
    return redacted


class CmdChainService:
    def __init__(self, store: CmdLedgerStore, binding: EnvironmentBinding,
                 calendar_port=None, source_asset_port=None,
                 fixed_asset_port=None):
        self._store = store
        self._binding = binding
        # SS2.14 source-asset enumeration port (slice-2 fix round 3
        # item 4): callable(source_ref, source_digest) ->
        # {"historical_identities": (...)} or None, resolving the
        # spec-external source assets a baseline binds.  The
        # initialization registrar verifies H_source_enum and
        # every historical entry against it and fails closed when
        # it is absent or a ref cannot be resolved.
        self._source_asset_port = source_asset_port
        # SS2.6.2 / SS2.7.1 fixed-asset port (Codex round-2
        # R2-04; round-13 fix batch 7): callable(asset_ref,
        # version_ref) -> content dict or None, resolving the
        # FIXED version of a Scope source asset or an M09 fade
        # candidate through the dedicated asset-read contract
        # (build_isolated_fixed_asset_port) -- deliberately NOT
        # the enumeration port above, whose contract answers a
        # different question.  The Scope / CONFIRM_FADE planners
        # and the baseline registrar verify against it in-lock
        # and fail closed when it is absent or a fixed version
        # cannot be resolved.
        self._fixed_asset_port = fixed_asset_port
        # SS2.9.3 / SS6.1 fixed-calendar port (slice-2 fix round
        # item 4): callable(iso_date) -> (is_open, prev_trade_date)
        # backed by the real M01 read_calendar adapter, or None.
        # None fails closed wherever the design requires the pinned
        # calendar (role commands, initialization trade_date).
        self._calendar_port = calendar_port

    def _calendar_prev_for(self, command_kind, draft_fields):
        """Previous trading day for REPLACE_ROLE spec derivation,
        from the injected M01 calendar port only."""
        if command_kind != "REPLACE_ROLE" or \
                self._calendar_port is None:
            return None
        bed = draft_fields["business_effective_date"]
        if isinstance(bed, datetime):
            bed = bed.date().isoformat()
        elif not isinstance(bed, str):
            bed = bed.isoformat()
        day = self._calendar_port(bed)
        return day[1] if day is not None else None

    def _derivation_context(self, draft_fields: dict) -> dict:
        """SS2.11.1 derivation context (fix round 2 group 2),
        sourced ONLY from registered records -- never from the
        draft's own claims: the proposal binding from the draft
        row itself; the current identity cycle and the current
        registry / scope bodies from the baseline + ledger
        reduction; the active tenure body from the role ledger;
        pool segment qualification keys from the persisted
        projection; the previous exited segment for an admission
        from the pool ledger, seeded with the baseline
        ACTIVE_POOL records (fix round 6 item 3).  Used identically at draft
        registration and in-lock at apply, so the W_draft and
        W_lock derivations read the same truth."""
        kind = draft_fields["command_kind"]
        typed = {}
        for key, value in (draft_fields.get("typed_payload") or ()):
            typed[key] = tuple(value) \
                if isinstance(value, (list, tuple)) else value
        ctx = {
            "command_id": draft_fields["command_id"],
            "environment_binding": self._binding.binding_digest,
            "proposal_ref": draft_fields["proposal_ref"],
            "proposal_version": draft_fields["proposal_version"],
        }
        store = self._store
        env = self._binding.binding_digest
        mid = typed.get("mainline_id") or typed.get("domain_id")
        registry_body = None
        scope_body = None
        scope_candidates = []
        registry_candidates = []
        baseline_segments = {}
        baseline_tenures = {}
        from engines.cmd_engine.write_set import (
            _baseline_records, _record_set,
            _require_baseline_pool_segment,
            _previous_exited_segment, _segment_key)
        for row in store.fetch_rows(
                "initialization_baseline",
                {"environment_binding_digest": env}):
            # Fix round 7 group 2 / fix round 8 group 1: the
            # baseline payload entrance reads through the ONE
            # shared record-set reader of the write set
            # (_record_set / _baseline_records), the same
            # reader the reduction entrance uses -- a payload
            # that is not a record set, a malformed list
            # element, a non-iterable baseline_records member
            # and a non-dict record all fail closed with
            # CmdContractError at both entrances, and the
            # legitimate list-pairs form is accepted by both.
            _payload = _record_set(
                row["baseline_payload"],
                "an initialization baseline payload")
            for record in _baseline_records(
                    _payload,
                    "an initialization baseline payload"):
                if row["snapshot_domain"] == \
                        "REGISTRY_LIVE_IDENTITY" and \
                        record.get("mainline_id") == mid:
                    registry_candidates.append(record)
                elif row["snapshot_domain"] == "LIVE_SCOPE" and \
                        record.get("mainline_id") == mid:
                    scope_candidates.append(record)
                elif row["snapshot_domain"] == \
                        "SAME_DAY_ROLE_AS_OF_T":
                    # Round-13 fix batch 8 (7886681103
                    # item 1): the derivation context now
                    # seeds the baseline role tenures exactly
                    # as _reduce does -- the pre-fix context
                    # read tenures from the ledger alone, so a
                    # baseline leader was invisible to the
                    # REPLACE / REVOKE / NORMAL_END derivation
                    # and those lawful commands were
                    # unreachable (planning and derivation
                    # read different truths).  The body is
                    # seeded AS-IS, effective_from and the
                    # end fields intact, and ledger events
                    # below overwrite it by role_record_id --
                    # baseline first, events on top, the
                    # reduction's own order.  A malformed
                    # persisted tenure fails closed here,
                    # symmetric with the pool segment guard.
                    if record.get("record_kind") != \
                            "ROLE_TENURE" or \
                            type(record.get(
                                "role_record_id")) is not str:
                        raise CmdContractError(
                            "SS2.11.1:a SAME_DAY baseline "
                            "record carries a record_kind "
                            "other than ROLE_TENURE or a "
                            "missing / mistyped "
                            "role_record_id; the derivation "
                            "context fails closed")
                    baseline_tenures[
                        record["role_record_id"]] = record
                elif row["snapshot_domain"] == \
                        "ACTIVE_POOL_T_MINUS_1":
                    # Fix round 6 item 3: baseline pool segments
                    # seed the derivation segment set exactly as
                    # _reduce seeds the write-set state.  The
                    # round-5 derivation read ledger events only,
                    # so the previous-segment lookup missed every
                    # baseline segment: a baseline segment exited
                    # by EXIT_POOL and re-admitted under the same
                    # key derived previous None here against the
                    # planner's baseline segment id -- a
                    # guaranteed EFFECT_BODY_MISMATCH on a legal
                    # command.
                    # Fix round 7 group 2: the baseline pool
                    # segment entrance carries the same guard
                    # as every other entrance -- a record with
                    # a missing / mistyped segment id or entry
                    # date, or a malformed qualification_key,
                    # fails closed with CmdContractError
                    # (_require_baseline_pool_segment), never a
                    # bare KeyError / TypeError from the seeding
                    # read.
                    _require_baseline_pool_segment(record)
                    baseline_segments[
                        record["qualification_segment_id"]] = record
        if registry_candidates:
            # Fix round 4 item 1: the current Registry body is
            # selected by the SAME deterministic rule as the
            # write-set reduction (Live wins, else the newest
            # cycle, ambiguity fails closed).  The round-3
            # overwrite chain let the last-listed non-Live
            # record win among several non-Live cycles, so a
            # baseline listing [cycle-2 void_duplicate, cycle-1
            # confirmed] derived the OLD confirmed body and the
            # void identity slipped the UB-06 restart gate.
            from engines.cmd_engine.write_set import (
                _select_current_registry_record)
            registry_body = _select_current_registry_record(
                registry_candidates, mainline_id=mid)
        if registry_body is None and scope_candidates:
            raise CmdContractError(
                "SS2.11.1:baseline Scope records exist for "
                f"{mid} but no current Registry body can be "
                "selected; the derivation context fails "
                "closed")
        if registry_body is not None:
            # Fix round 5 residual R2 (derivation side): the
            # selected Live current body must pair with exactly
            # one baseline Scope record -- including when there
            # are NO Scope candidates at all, which the round-4
            # shape never checked.  The pairing rule is the
            # shared _paired_scope_record of the write set, so
            # derivation and reduction read the same truth.
            from engines.cmd_engine.write_set import (
                _paired_scope_record)
            scope_body = _paired_scope_record(
                registry_body, scope_candidates, mainline_id=mid)
        events = store.fetch_rows(
            "domain_event_ledger",
            {"environment_binding_digest": env})
        events.sort(key=lambda r: (r["cmd_applied_at"],
                                   r["domain_event_id"]))
        tenure_by_id = dict(baseline_tenures)
        segments = dict(baseline_segments)
        exit_segment_ids = set()
        for row in events:
            # Fix round 7 group 3 / fix round 8 group 1: the
            # event body is read through the shared record-set
            # reader -- a non-record body or a malformed list
            # element fails closed with CmdContractError at
            # this entrance exactly as at the reduction
            # entrance, never a bare AttributeError / TypeError
            # / ValueError and never a silent mis-read.
            body = _record_set(
                row["event_body"],
                f"ledger event {row['domain_event_id']} event body")
            record_kind = body.get("record_kind")
            # Fix round 6 item 4: the same discipline as the
            # write-set reduction (_reduce) -- the in-body
            # record_kind must equal the ledger row's
            # event_kind; a body claiming a kind its row does
            # not carry fails closed here too, never silently
            # re-interpreted under the claimed kind.
            if record_kind != row["event_kind"]:
                raise CmdContractError(
                    "SS2.11.1:ledger event "
                    f"{row['domain_event_id']} carries "
                    f"event_kind {row['event_kind']!r} but its "
                    f"body record_kind is {record_kind!r}; the "
                    "derivation context fails closed")
            if record_kind == "REGISTRY_RECORD" and \
                    body.get("mainline_id") == mid:
                registry_body = body
            elif record_kind == "SCOPE_RECORD" and \
                    body.get("mainline_id") == mid:
                scope_body = body
            elif record_kind == "ROLE_TENURE":
                # Fix round 6 item 4 (same-class guard, same
                # loop): a tenure body without its record id is
                # a contract error, never a bare KeyError.
                # Fix round 7 group 3: the guard is a TYPE
                # guard, not a None check -- a mistyped (e.g.
                # unhashable) id fails closed here too, never a
                # bare TypeError from the dict assignment.
                if type(body.get("role_record_id")) is not str:
                    raise CmdContractError(
                        "SS2.11.1:ledger event "
                        f"{row['domain_event_id']} ROLE_TENURE "
                        "body carries a missing or mistyped "
                        "role_record_id; the derivation context "
                        "fails closed")
                tenure_by_id[body["role_record_id"]] = body
            elif record_kind == "POOL_QUALIFICATION_RECORD":
                # Fix round 7 group 3: type guards (not None
                # checks), and the qualification_key is
                # validated through the one key reader AT
                # INGESTION, for every command kind -- the
                # round-6 shape validated it only inside the
                # ADMIT branch, so a non-ADMIT command's
                # derivation accepted a malformed key and the
                # planner's key reader died on it later with a
                # bare KeyError.
                if type(body.get("qualification_segment_id")) \
                        is not str or \
                        type(body.get("entry_trade_date")) is not str:
                    raise CmdContractError(
                        "SS2.11.1:ledger event "
                        f"{row['domain_event_id']} pool body "
                        "carries a missing or mistyped "
                        "qualification_segment_id / "
                        "entry_trade_date; the derivation "
                        "context fails closed")
                _segment_key(body)
                segments[body["qualification_segment_id"]] = body
            elif record_kind == "POOL_EXIT_EVENT":
                # Fix round 7 group 3: type guard, not a None
                # check -- an unhashable segment id fails
                # closed, never a bare TypeError from the set
                # add.
                if type(body.get("qualification_segment_id")) \
                        is not str:
                    raise CmdContractError(
                        "SS2.11.1:ledger event "
                        f"{row['domain_event_id']} pool exit "
                        "body carries a missing or mistyped "
                        "qualification_segment_id; the "
                        "derivation context fails closed")
                exit_segment_ids.add(
                    body["qualification_segment_id"])
        from core.contracts.cmd import strip_record_header
        if registry_body is not None:
            ctx["identity_cycle_id"] = \
                registry_body.get("identity_cycle_id")
        if kind == "RESTART_MAINLINE":
            ctx["identity_cycle_id"] = typed.get("identity_cycle_id")
        if kind == "RESTART_MAINLINE" and registry_body is not None:
            # SS2.5.2 (fix round 3 item 3): the RESTART registry
            # spec body binds the target's existing identity_status
            # from its current registry body (draft-stage body
            # without the 14-field UnifiedFormalRecordHeader).
            ctx["current_registry_body"] = strip_record_header(
                registry_body)
        if kind == "EXIT_LIVE":
            if registry_body is not None:
                ctx["current_registry_body"] = strip_record_header(
                    registry_body)
            if scope_body is not None:
                ctx["current_scope_body"] = strip_record_header(
                    scope_body)
            segment_keys = {}
            # Fix round 9 (C leg, same-class closure): the
            # container itself is guarded before the element
            # loop -- the round-8 shape iterated the raw
            # value, so an int container escaped as a bare
            # TypeError, a bare string silently unpacked into
            # one-character segment ids and a mapping silently
            # iterated its keys.  Elements keep the round-8
            # skip discipline below.
            _declared_segment_ids = typed.get(
                "active_pool_segment_ids")
            if _declared_segment_ids is not None and \
                    not isinstance(_declared_segment_ids,
                                   (list, tuple)):
                raise CmdContractError(
                    "SS2.11.1:active_pool_segment_ids must be "
                    "a list of segment id strings; the "
                    "derivation context fails closed")
            for segment_id in _declared_segment_ids or ():
                # Fix round 8 group 3: an element that is not a
                # string is simply not a persisted segment id
                # (segment ids are strings by contract) -- the
                # tenure-target discipline of fix round 7
                # group 3 applied to this adjacent read: skip
                # it, never let an unhashable element raise a
                # bare TypeError from the projection fetch or
                # the dict assignment below.
                if type(segment_id) is not str:
                    continue
                prow = store.fetch_one(
                    "active_pool_segment_projection",
                    {"environment_binding_digest": env,
                     "qualification_segment_id": segment_id})
                if prow is not None:
                    segment_keys[segment_id] = (
                        prow["stock_id"], prow["domain_type"],
                        prow["domain_id"], prow["path_id"])
            ctx["pool_segment_keys"] = segment_keys
        if kind in ("REPLACE_ROLE", "REVOKE_ROLE",
                    "NORMAL_END_ROLE"):
            target = typed.get("old_role_record_id")
            # Fix round 7 group 3: an unhashable typed target
            # is simply not an active tenure -- the round-6
            # shape let the membership test raise a bare
            # TypeError.
            if type(target) is str and target in tenure_by_id:
                ctx["active_tenure_body"] = strip_record_header(
                    tenure_by_id[target])
        if kind == "ADMIT_POOL_QUALIFICATION":
            seg_key = (typed.get("stock_id"),
                       typed.get("domain_type"),
                       typed.get("domain_id"), typed.get("path_id"))
            # Fix round 7 group 1: the previous segment is
            # read through the shared _previous_exited_segment
            # rule (greatest entry_trade_date; ties to the
            # last inserted -- baseline seeds first, then
            # ledger segments in application order), the same
            # rule the ADMIT planner reads, so the derived
            # spec and the planned body can never disagree on
            # a same-day tie.  Every segment in the set was
            # qkey-validated at ingestion above (group 3),
            # for every command kind, so the round-6 inline
            # re-validation here is subsumed.
            ctx["previous_qualification_segment_id"] = \
                _previous_exited_segment(
                    segments, seg_key, exit_segment_ids)
        return ctx

    # -- identity (SS4.2 / SS4.5 step 1) ------------------------------------

    def _verify(self, actor: dict, expected_kind: str) -> dict:
        """Verify an actor dict against the identity registry (M8).

        The dict must name a registered (principal_id, principal_kind)
        whose registration id matches the dict's claimed
        identity_registration_id exactly; anything else -- including a
        hand-built dict reusing a real principal_id -- is rejected
        before any state is read or written.
        """
        if not isinstance(actor, dict):
            raise CmdContractError("actor must be a registered identity row")
        principal_id = actor.get("principal_id")
        principal_kind = actor.get("principal_kind")
        claimed_ref = actor.get("identity_registration_id")
        if not principal_id or not principal_kind or not claimed_ref:
            raise CmdContractError(
                "actor is missing principal_id / principal_kind / "
                "identity_registration_id; unverified actors are rejected")
        row = self._verify_identity_row(
            principal_id=principal_id, principal_kind=principal_kind,
            environment_scope=self._binding.binding_digest)
        if row["identity_registration_id"] != claimed_ref:
            raise CmdContractError(
                "actor identity_registration_id does not match the "
                "registered identity; forged actor dict rejected (SS4.5)")
        if principal_kind != expected_kind:
            raise CmdContractError(
                f"entry requires {expected_kind}, got {principal_kind}")
        return row

    def _identity_registrar_gate(self, *, registrar, environment_scope,
                                 scope_rows, existing) -> None:
        """Round-4 group 1: the registrar gate for register_identity,
        shared by the main path and the uniqueness-conflict exit.

        Round-5 ruling 1 (comment 7838017353): there is NO runtime
        bootstrap.  With an empty scope register_identity refuses
        before this gate is reached -- SS4.4.2's only legal
        bootstrap is the one-time deployment superuser seeding the
        first CMD_IDENTITY_REGISTRAR row from deployment DDL, so
        the first row in any scope arrives by seed insert, never by
        a service call (the round-4 position that the pinned
        binding_digest is itself an anchor is rejected: a pinned
        scope stops a caller choosing an arbitrary scope, it does
        not authenticate the first registrant).  Once the scope is
        seeded, EVERY call -- new registration or replay -- must
        present a verified registrar dict: only the
        CMD_IDENTITY_REGISTRAR may register new rows, and an
        existing row may be replayed only by the registrar or by
        that row's own principal.
        """
        if registrar is None:
            raise CmdContractError(
                "register_identity requires a verified "
                "CMD_IDENTITY_REGISTRAR actor (SS4.2); the gate also "
                "covers replays of existing rows (round-3 item 26)")
        reg_row = self._verify_identity_row(
            principal_id=registrar.get("principal_id"),
            principal_kind=registrar.get("principal_kind"),
            environment_scope=environment_scope)
        if reg_row["identity_registration_id"] != \
                registrar.get("identity_registration_id"):
            raise CmdContractError(
                "registrar identity_registration_id does not match "
                "the registered identity; forged registrar rejected "
                "(SS4.2)")
        is_registrar = \
            reg_row["principal_kind"] == "CMD_IDENTITY_REGISTRAR"
        is_self_replay = existing is not None and \
            reg_row["identity_registration_id"] == \
            existing["identity_registration_id"]
        if existing is None and not is_registrar:
            raise CmdContractError(
                "new identity registrations must be performed by a "
                "verified CMD_IDENTITY_REGISTRAR (SS4.2)")
        if existing is not None and not is_registrar and \
                not is_self_replay:
            raise CmdContractError(
                "an existing identity row may be replayed only by "
                "the CMD_IDENTITY_REGISTRAR or by that row's own "
                "principal (SS4.2); unauthenticated replay is "
                "refused (round-3 item 26)")

    def register_identity(self, *, principal_id: str, principal_kind: str,
                          environment_scope: str, db_role_name: str,
                          credential_binding_ref: str,
                          identity_provider_ref: str,
                          allowed_formal_history_domains: tuple = (),
                          registrar: dict | None = None) -> dict:
        _closed(principal_kind, PRINCIPAL_KINDS, "principal_kind")
        # Round-4 group 1: the environment scope is pinned to this
        # service's binding digest.  Round 3 accepted any caller-named
        # scope, so a caller could open a fresh arbitrary scope and
        # bootstrap it as its own registrar / approver root.
        if environment_scope != self._binding.binding_digest:
            raise CmdContractError(
                "environment_scope must equal the service environment "
                "binding_digest; caller-chosen scopes are refused "
                "(SS4.2 / SS9.2.1, round-4 group 1)")
        # Round-4 group 1: a non-dict registrar escaped as a bare
        # AttributeError on .get; the type is checked up front.
        if registrar is not None and not isinstance(registrar, dict):
            raise CmdContractError(
                "registrar must be a registered identity row dict or "
                "None; unverified registrars are rejected (SS4.2)")
        # Round-3 item 26: the registrar gate runs BEFORE the replay
        # return and the whole check-then-write runs inside one
        # transaction under the SS5.5 environment single lock.
        try:
            with self._store.transaction():
                self._store.acquire_environment_lock(
                    environment_lock_key(environment_scope))
                existing = self._store.fetch_one(
                    "trusted_identity_registration",
                    {"principal_id": principal_id,
                     "environment_scope": environment_scope,
                     "db_role_name": db_role_name},
                )
                scope_rows = self._store.fetch_rows(
                    "trusted_identity_registration",
                    {"environment_scope": environment_scope})
                if not scope_rows:
                    # Round-5 ruling 1 (comment 7838017353): the
                    # service-layer bootstrap branch is DELETED.
                    # SS4.4.2 fixes the only legal bootstrap: a
                    # one-time deployment superuser seeds the first
                    # CMD_IDENTITY_REGISTRAR row from deployment
                    # DDL; every later row is registered by that
                    # seeded registrar under the gate below.  An
                    # empty scope therefore refuses EVERY kind --
                    # round 4 let a first-comer self-register as
                    # registrar (and then as OWNER_APPROVER) because
                    # a pinned scope authenticates nothing.
                    raise CmdContractError(
                        "identity registry is empty in this "
                        "environment scope; register_identity cannot "
                        "bootstrap: the first CMD_IDENTITY_REGISTRAR "
                        "row is seeded by the deployment / probe "
                        "setup only (SS4.4.2), and runtime "
                        "self-registration of the first row is "
                        "refused")
                self._identity_registrar_gate(
                    registrar=registrar,
                    environment_scope=environment_scope,
                    scope_rows=scope_rows, existing=existing)
                if existing is not None:
                    if existing["principal_kind"] != principal_kind:
                        raise CmdContractError(
                            "identity registration key reused with a "
                            "different kind")
                    # Round-4 group 1 (supplement, issue #15 comment
                    # 7837369544): a REVOKED row is never replayed --
                    # round 3 returned the row (full, then gated)
                    # without consulting the revocation table, so a
                    # revoked identity could be re-harvested through
                    # the replay path.
                    revoked = self._store.fetch_rows(
                        "identity_revocation_event",
                        {"identity_registration_id":
                         existing["identity_registration_id"]})
                    if revoked:
                        raise CmdContractError(
                            "identity registration is revoked; "
                            "replay of a revoked row is refused "
                            "(SS4.2)")
                    # Round-4 group 1: the replay return is redacted;
                    # it never carries identity_registration_id.
                    return _redacted_identity_row(existing)
                fields = {
                    "allowed_formal_history_domains":
                        tuple(allowed_formal_history_domains),
                    "credential_binding_ref": credential_binding_ref,
                    "db_role_name": db_role_name,
                    "environment_scope": environment_scope,
                    "identity_provider_ref": identity_provider_ref,
                    "identity_registration_id": _uid("idir"),
                    "principal_id": principal_id,
                    "principal_kind": principal_kind,
                    "verified_at": _now(),
                }
                digest = digest_of("TrustedIdentityRegistration", fields)
                row = dict(fields)
                row["allowed_formal_history_domains"] = [
                    d.value for d in allowed_formal_history_domains
                ]
                row["registration_digest"] = digest
                self._store.insert_row("trusted_identity_registration", row)
                return row
        except CmdUniqueViolation:
            # A concurrent registration of the same key landed first;
            # resolve to replay-or-reject, never a raw store error.
            # Round-4 group 1: this exit RE-RUNS the registrar gate
            # against the raced row before resolving, and the replay
            # it returns is redacted like every other replay.
            raced = self._store.fetch_one(
                "trusted_identity_registration",
                {"principal_id": principal_id,
                 "environment_scope": environment_scope,
                 "db_role_name": db_role_name},
            )
            if raced is not None and \
                    raced["principal_kind"] == principal_kind:
                revoked = self._store.fetch_rows(
                    "identity_revocation_event",
                    {"identity_registration_id":
                     raced["identity_registration_id"]})
                if revoked:
                    raise CmdContractError(
                        "identity registration is revoked; replay "
                        "of a revoked row is refused (SS4.2)")
                scope_rows = self._store.fetch_rows(
                    "trusted_identity_registration",
                    {"environment_scope": environment_scope})
                self._identity_registrar_gate(
                    registrar=registrar,
                    environment_scope=environment_scope,
                    scope_rows=scope_rows, existing=raced)
                return _redacted_identity_row(raced)
            raise CmdContractError(
                "identity registration hit a uniqueness conflict that "
                "does not resolve to the same registration key (SS4.2)")

    def _verify_identity_row(self, *, principal_id: str,
                             principal_kind: str,
                             environment_scope: str) -> dict:
        """Private registry lookup returning the FULL row (round-5
        group 1 residual, comment 7838017353).  Round 4 exposed this
        as the public verify_identity: any caller could read any
        principal's full row -- identity_registration_id included --
        with no caller verification and a caller-chosen scope, and
        the returned id is exactly the credential _verify demands,
        so the public oracle handed out working impersonation
        material.  The lookup is now private to the verified entry
        paths (_verify, the registrar gate, residue closure, refusal
        attribution); no public full-row read exists."""
        _closed(principal_kind, PRINCIPAL_KINDS, "principal_kind")
        row = self._store.fetch_one(
            "trusted_identity_registration",
            {"principal_id": principal_id, "principal_kind": principal_kind,
             "environment_scope": environment_scope},
        )
        if row is None:
            raise CmdContractError(
                f"identity not registered: {principal_id}/{principal_kind}"
            )
        revoked = self._store.fetch_rows(
            "identity_revocation_event",
            {"identity_registration_id": row["identity_registration_id"]},
        )
        if revoked:
            raise CmdContractError(
                f"identity revoked: {row['identity_registration_id']}"
            )
        return row

    def revoke_identity(self, *, identity_registration_id: str,
                        revoker: dict) -> dict:
        # Round-2 item 26: the target must exist and revocation is
        # single-use; round 1 inserted a revocation event for unknown
        # or already-revoked registrations without complaint.
        # Round-3 item 26: the check-then-write now runs inside one
        # transaction under the environment single lock with the
        # checks repeated inside the lock, and the revocation table
        # carries a UNIQUE constraint on identity_registration_id as
        # the physical backstop; round 2 checked lock-free, so two
        # concurrent revocations could both land.
        # Round-4 group 1: the revoker's verification itself moves
        # INSIDE the lock (round 3 verified the revoker before the
        # transaction opened, so a revoker revoked in the gap was
        # still honoured), and the target's environment_scope is
        # checked against this service's binding digest.
        target = self._store.fetch_one(
            "trusted_identity_registration",
            {"identity_registration_id": identity_registration_id})
        if target is None:
            raise CmdContractError(
                "revocation target identity registration does not exist "
                "(SS4.2)")
        try:
            with self._store.transaction():
                self._store.acquire_environment_lock(
                    environment_lock_key(target["environment_scope"]))
                revoker = self._verify(revoker, "CMD_IDENTITY_REGISTRAR")
                locked_target = self._store.fetch_one(
                    "trusted_identity_registration",
                    {"identity_registration_id":
                     identity_registration_id})
                if locked_target is None:
                    raise CmdContractError(
                        "revocation target identity registration does "
                        "not exist (SS4.2)")
                if locked_target["environment_scope"] != \
                        self._binding.binding_digest:
                    raise CmdContractError(
                        "revocation target belongs to a different "
                        "environment scope than this service's "
                        "binding; cross-scope revocation refused "
                        "(SS4.2, round-4 group 1)")
                prior = self._store.fetch_rows(
                    "identity_revocation_event",
                    {"identity_registration_id":
                     identity_registration_id})
                if prior:
                    raise CmdContractError(
                        "identity already revoked; revocation is "
                        "single-use (SS4.2)")
                fields = {
                    "revocation_event_id": _uid("irev"),
                    "identity_registration_id": identity_registration_id,
                    "revoked_at": _now(),
                    "revoker_principal_id": revoker["principal_id"],
                    "revoker_principal_kind": revoker["principal_kind"],
                    "revoker_verified_identity_ref":
                        revoker["identity_registration_id"],
                }
                fields["event_digest"] = sha256_hex(canonical_encode(
                    tuple(sorted(fields.items()))))
                self._store.insert_row("identity_revocation_event", fields)
                return fields
        except CmdUniqueViolation:
            raise CmdContractError(
                "identity already revoked; revocation is single-use "
                "(SS4.2)")

    # -- stage 1: proposal registration (SS3.5 / SS4.4.1 / SS10.2) ----------

    def _audit_principal_for_refusal(self, producer) -> dict:
        """Round-4 group 11: the audit principal for a refusal whose
        raiser cannot be verified through the normal entry gate --
        the caller's verified identity row when it CAN be verified
        against the registry, otherwise the unauthenticated-subject
        convention (self-declared id / kind, verified ref
        "UNAUTHENTICATED")."""
        if isinstance(producer, dict) and producer.get("principal_id") \
                and producer.get("principal_kind"):
            try:
                row = self._verify_identity_row(
                    principal_id=producer["principal_id"],
                    principal_kind=producer["principal_kind"],
                    environment_scope=self._binding.binding_digest)
            except Exception:
                # Round-5 group 11: the attribution lookup must
                # never mask the refusal it serves -- a registry
                # read failure (contract or store) degrades the
                # audit principal to the unauthenticated-subject
                # convention instead of penetrating as a raw error
                # with no audit row at all.
                row = None
            if row is not None and \
                    row["identity_registration_id"] == \
                    producer.get("identity_registration_id"):
                return row
        return {
            "principal_id": str(
                producer.get("principal_id") or "UNVERIFIED")
            if isinstance(producer, dict) else "UNVERIFIED",
            "principal_kind": str(
                producer.get("principal_kind") or "UNVERIFIED")
            if isinstance(producer, dict) else "UNVERIFIED",
            "identity_registration_id": "UNAUTHENTICATED",
        }

    def _check_proposal_reuse_audited(self, existing: dict, *,
                                      principal: dict, **kwargs) -> None:
        """Round-4 group 11: an exact-key reuse mismatch at
        register_proposal leaves an ADMISSION_REJECTION audit row
        before the error propagates (round 3 raised bare)."""
        try:
            self._check_proposal_reuse(existing, **kwargs)
        except CmdContractError:
            self._source_refusal_audit(
                principal=principal,
                detail_ref="SS3.5:register_proposal:exact-key-reuse")
            raise

    def register_proposal(self, *, exact_key: ExactProposalKey,
                          proposal_kind: str, proposal_source_kind: str,
                          proposal_version: int, proposal_digest: str,
                          producer_module: str, producer: dict,
                          original_trade_date=None,
                          target_identity_key: str | None = None,
                          identity_classification: str | None = None,
                          recommendation_action: str | None = None,
                          qualification_domain: str | None = None) -> dict:
        if not isinstance(exact_key, ExactProposalKey):
            # Round-5 group 11: a non-ExactProposalKey argument
            # escaped as a bare AttributeError on attribute access;
            # the refusal is type-checked and audited like every
            # other refusal at this entry.
            self._source_refusal_audit(
                principal=self._audit_principal_for_refusal(producer),
                detail_ref="SS3.5:register_proposal:exact-key-type")
            raise CmdContractError(
                "exact_key must be an ExactProposalKey, got "
                f"{type(exact_key).__name__} (SS10.2); refusal "
                "audited")
        if type(proposal_source_kind) is not str or \
                proposal_source_kind not in PROPOSAL_SOURCE_KINDS:
            # Round-4 group 11: a source kind outside the frozen set
            # was refused by _closed BEFORE the producer was verified,
            # so no audit could name a principal.  The refusal now
            # verifies the caller when possible and leaves an
            # ADMISSION_REJECTION audit row -- under the verified
            # identity, or under the unauthenticated-subject
            # convention when the caller cannot be verified.
            # Round-5 group 11: a non-str (possibly unhashable)
            # source kind takes the same audited path -- round 4's
            # bare ``in`` test raised a raw TypeError on an
            # unhashable value before any audit could be written.
            self._source_refusal_audit(
                principal=self._audit_principal_for_refusal(producer),
                detail_ref=(
                    "SS3.5:register_proposal:source-kind-outside-set:"
                    f"{proposal_source_kind}"))
            raise CmdContractError(
                f"proposal_source_kind={proposal_source_kind!r} is "
                f"outside the frozen set {sorted(PROPOSAL_SOURCE_KINDS)}"
                " (SS3.5); refusal audited")
        _closed(proposal_source_kind, PROPOSAL_SOURCE_KINDS,
                "proposal_source_kind")
        # SS3.5 / SS4.4.1 producer binding for the frozen four source
        # kinds (round-2 item 1).
        expected_producer_kind = {
            "SYSTEM": "SYSTEM_PROPOSAL_PRODUCER",
            "MANUAL": "MANUAL_PROPOSER",
            "OP_OPINION": "AI_OP",
            "ANALYST_R2_PROMOTION": "ANALYST_REVIEWER",
        }[proposal_source_kind]
        producer = self._verify(producer, expected_producer_kind)
        if type(proposal_kind) is not str:
            # Round-5 group 11: an unhashable proposal_kind escaped
            # resolve_proposal_source's frozenset membership tests
            # as a bare TypeError with no audit.
            self._source_refusal_audit(
                principal=producer,
                detail_ref="SS3.5:register_proposal:proposal-kind-type")
            raise CmdContractError(
                "proposal_kind must be a str, got "
                f"{type(proposal_kind).__name__} (SS3.5); refusal "
                "audited")
        if type(proposal_version) is not int:
            # Round-5 group 9: proposal_version is a strict int --
            # round 4's int() coercions in the reuse comparison let
            # 1.9 or "1" impersonate version 1 at replay.
            # Round-6 group 5: the type refusal leaves the same
            # ADMISSION_REJECTION audit the sibling entries leave.
            self._source_refusal_audit(
                principal=producer,
                detail_ref="SS3.5:register_proposal:"
                           "proposal-version-type")
            raise CmdContractError(
                "proposal_version must be an int, got "
                f"{type(proposal_version).__name__} "
                f"{proposal_version!r} (SS3.5, round-5 group 9)")
        try:
            command_kind, blocked_reason = resolve_proposal_source(
                proposal_kind=proposal_kind,
                proposal_source_kind=proposal_source_kind,
                producer_module=producer_module,
                identity_classification=identity_classification,
                recommendation_action=recommendation_action,
                qualification_domain=qualification_domain)
            # Round-4 group 9 (PM ruling, issue #15 comment
            # 7837133347): the ExactProposalKey producer component is
            # cross-checked against the producer_module argument
            # under the SS10.2 fixed mapping -- SYSTEM: the component
            # IS the producing module (M08/M09/M10/M11); MANUAL: the
            # component is MANUAL_PROPOSER; OP_OPINION: the component
            # is AI_OP.  Round 3 fixed the OP_OPINION shape as
            # unregistrable because its five-value reading of the
            # SS10.2 set had no AI_OP; the PM ruling restores the
            # frozen Contract permission table row 1 (the AI operator
            # submits OP_OPINION registrations to
            # ProposalRegistration), AI_OP joins the component closed
            # set, and the opinion registration port is open again:
            # it resolves to no command kind and is refused at
            # enqueue.  ANALYST_R2_PROMOTION never reaches this point
            # (resolve_proposal_source fails closed first).
            expected_key_source = {
                "SYSTEM": producer_module,
                "MANUAL": "MANUAL_PROPOSER",
                "OP_OPINION": "AI_OP",
            }.get(proposal_source_kind)
            if expected_key_source is None:
                raise CmdContractError(
                    f"no SS10.2 fixed producer component exists for a "
                    f"{proposal_source_kind} registration (SS10.2)")
            if exact_key.producer_module_or_source != expected_key_source:
                raise CmdContractError(
                    f"exact_key.producer_module_or_source="
                    f"{exact_key.producer_module_or_source!r} does not "
                    f"equal the SS10.2 fixed producer component "
                    f"{expected_key_source!r} for a "
                    f"{proposal_source_kind} registration "
                    f"(producer_module={producer_module!r}); forged "
                    "producer components are refused (SS10.2 / SS4.4.1)")
        except CmdContractError:
            # S1: a source-class refusal at this entry leaves an
            # ADMISSION_REJECTION audit row before the error propagates.
            self._source_refusal_audit(
                principal=producer,
                detail_ref=f"SS3.5:register_proposal:{proposal_source_kind}")
            raise
        # SS4.4.1 field discipline: MANUAL and OP_OPINION registrations
        # carry producer_module / pinned_version_ref = None; the full
        # ExactProposalKey triple still lives in exact_proposal_key.
        if proposal_source_kind in ("MANUAL", "OP_OPINION"):
            stored_module = None
            stored_pinned = None
        else:
            stored_module = producer_module
            stored_pinned = exact_key.pinned_version_ref
        # Round-5 group 9: the exact-key lookup, the MANUAL
        # consumption check and the insert run inside ONE
        # SS5.5 environment-lock transaction.  Round 4 read the
        # consumption state OUTSIDE any lock and inserted later, so
        # two concurrent registrations of the same ManualProposal
        # could both pass the consumption check and both insert
        # (the store's partial unique index on the pinned manual id
        # is the physical backstop).  Refusals detected inside the
        # transaction travel out as marker exceptions: their
        # ADMISSION_REJECTION audits are written AFTER the
        # transaction closes, because an audit written inside would
        # roll back with the refusal.
        try:
            with self._store.transaction():
                self._store.acquire_environment_lock(
                    environment_lock_key(self._binding.binding_digest))
                existing = self._find_proposal_by_exact_key(exact_key)
                if proposal_source_kind == "MANUAL":
                    # Round-4 group 9: the registration CONSUMES one
                    # specific ManualProposal -- the one named by the
                    # exact key's pinned_version_ref, which for a
                    # MANUAL registration IS the manual_proposal_id
                    # (SS10.2).  Its command_kind, its proposer, its
                    # payload digest and its physical subject must
                    # all match this registration, and no other
                    # registration may already consume the same
                    # proposal.  Round 3 matched ANY manual row with
                    # the same kind / proposer / digest, so one
                    # manual proposal could be bound by arbitrarily
                    # many registrations and the subject was never
                    # checked.  Round-4 group 11: a missing or
                    # mismatched binding leaves an ADMISSION_REJECTION
                    # audit row before the error propagates.
                    manual_id = exact_key.pinned_version_ref
                    mp_row = self._store.fetch_one(
                        "manual_proposal",
                        {"manual_proposal_id": manual_id,
                         "environment_binding_digest":
                         self._binding.binding_digest})
                    binding_failures = []
                    if mp_row is None:
                        binding_failures.append(
                            "manual_proposal_id not found")
                    else:
                        if mp_row["command_kind"] != proposal_kind:
                            binding_failures.append("command_kind")
                        if mp_row["proposer_principal_id"] != \
                                producer["principal_id"]:
                            binding_failures.append("proposer")
                        if mp_row["payload_digest"] != proposal_digest:
                            binding_failures.append("payload_digest")
                        if mp_row["physical_subject_ref"] != \
                                target_identity_key:
                            binding_failures.append("physical_subject_ref")
                    if not binding_failures and mp_row is not None:
                        for other in self._store.fetch_rows(
                                "proposal_registration",
                                {"environment_binding_digest":
                                 self._binding.binding_digest,
                                 "proposal_source_kind": "MANUAL"}):
                            if existing is not None and \
                                    other["registration_id"] == \
                                    existing["registration_id"]:
                                continue
                            other_key = other.get(
                                "exact_proposal_key")
                            # Round-7 supplement item 2 (comment
                            # 7840250862): the stored key passes the
                            # SAME three-component shape check as
                            # the lookup before .get is called on
                            # it.  Rounds 1-6 defaulted a falsy
                            # value to {} and called .get on any
                            # truthy value, so a non-dict stored key
                            # (old-schema / planted row) escaped as
                            # a bare AttributeError no handler
                            # caught; the malformed determination
                            # now raises _MalformedStoredKeyError
                            # and leaves through the audited exit.
                            if not isinstance(other_key, dict) or \
                                    set(other_key.keys()) != {
                                        "producer_module_or_source",
                                        "proposal_id",
                                        "pinned_version_ref"} or \
                                    any(not isinstance(
                                            other_key[k], str) or
                                        not other_key[k]
                                        for k in other_key):
                                raise _MalformedStoredKeyError(
                                    "stored exact_proposal_key on "
                                    "a MANUAL registration is "
                                    "malformed (must be exactly the "
                                    "three non-empty string "
                                    "components); registration "
                                    f"{other.get('registration_id')} "
                                    "(SS10.2, round-7 supplement "
                                    "item 2)")
                            if other_key.get(
                                    "pinned_version_ref") == manual_id:
                                binding_failures.append(
                                    "manual_proposal already consumed "
                                    f"by {other['registration_id']}")
                                break
                    if binding_failures:
                        raise _ManualBindingFailure(binding_failures)
                if existing is not None:
                    try:
                        self._check_proposal_reuse(
                            existing,
                            proposal_digest=proposal_digest,
                            proposal_kind=proposal_kind,
                            proposal_source_kind=proposal_source_kind,
                            proposal_version=proposal_version,
                            stored_module=stored_module,
                            producer_principal_id=producer["principal_id"],
                            target_identity_key=target_identity_key)
                    except CmdContractError:
                        raise _ProposalReuseMismatch(existing)
                    return existing
                fields = {
                    "environment_binding": self._binding,
                    "exact_proposal_key": (
                        exact_key.producer_module_or_source,
                        exact_key.proposal_id,
                        exact_key.pinned_version_ref,
                    ),
                    "original_trade_date": original_trade_date,
                    "pinned_version_ref": stored_pinned,
                    "producer_module": stored_module,
                    "producer_principal_id": producer["principal_id"],
                    "producer_principal_kind": producer["principal_kind"],
                    "producer_verified_identity_ref":
                        producer["identity_registration_id"],
                    "proposal_digest": proposal_digest,
                    "proposal_id": exact_key.proposal_id,
                    "proposal_kind": proposal_kind,
                    "proposal_source_kind": proposal_source_kind,
                    "proposal_version": proposal_version,
                    "registered_at": _now(),
                    "registration_id": _uid("preg"),
                    "target_identity_key": target_identity_key,
                }
                digest = digest_of("ProposalRegistration", fields)
                row = {
                    "registration_id": fields["registration_id"],
                    "environment_binding_digest":
                        self._binding.binding_digest,
                    "exact_proposal_key": {
                        "producer_module_or_source":
                            exact_key.producer_module_or_source,
                        "proposal_id": exact_key.proposal_id,
                        "pinned_version_ref": exact_key.pinned_version_ref,
                    },
                    "proposal_id": exact_key.proposal_id,
                    "proposal_kind": proposal_kind,
                    "proposal_source_kind": proposal_source_kind,
                    "proposal_version": proposal_version,
                    "proposal_digest": proposal_digest,
                    "pinned_version_ref": stored_pinned,
                    "producer_module": stored_module,
                    "producer_principal_id": producer["principal_id"],
                    "producer_principal_kind": producer["principal_kind"],
                    "producer_verified_identity_ref":
                        producer["identity_registration_id"],
                    "original_trade_date": original_trade_date,
                    "target_identity_key": target_identity_key,
                    "resolved_command_kind": command_kind,
                    "source_blocked_reason": blocked_reason,
                    "registered_at": fields["registered_at"],
                    "registration_digest": digest,
                }
                self._store.insert_row("proposal_registration", row)
                return row
        except _ManualBindingFailure as failure:
            self._source_refusal_audit(
                principal=producer,
                detail_ref=(
                    "SS3.5:register_proposal:manual-binding:"
                    + ",".join(failure.failures)))
            raise CmdContractError(
                "MANUAL registration must reference and consume "
                "the specific ManualProposal named by "
                "pinned_version_ref (= manual_proposal_id), with "
                "matching kind / proposer / payload digest / "
                f"physical subject; failures: {failure.failures} "
                "(SS3.5.1 / SS10.2)")
        except _ProposalReuseMismatch as mismatch:
            self._check_proposal_reuse_audited(
                mismatch.existing, principal=producer,
                proposal_digest=proposal_digest,
                proposal_kind=proposal_kind,
                proposal_source_kind=proposal_source_kind,
                proposal_version=proposal_version,
                stored_module=stored_module,
                producer_principal_id=producer["principal_id"],
                target_identity_key=target_identity_key)
            return mismatch.existing
        except CmdUniqueViolation:
            # Round-2 item 13/29: a concurrent registration of the
            # same exact key resolves to replay-or-reject, never to
            # a raw store error.  Round-5 group 11: an UNRESOLVABLE
            # conflict now also leaves an ADMISSION_REJECTION audit
            # row instead of escaping bare.
            try:
                raced = self._find_proposal_by_exact_key(exact_key)
            except _MalformedStoredKeyError:
                # Round-6 group 11: a malformed stored key found on
                # THIS exit escaped bare -- the sibling
                # except CmdContractError clause cannot catch an
                # error raised inside this handler, so the audit is
                # written here.
                self._source_refusal_audit(
                    principal=producer,
                    detail_ref="SS3.5:register_proposal:"
                               "unique-conflict-malformed-key")
                raise
            if raced is not None:
                self._check_proposal_reuse_audited(
                    raced, principal=producer,
                    proposal_digest=proposal_digest,
                    proposal_kind=proposal_kind,
                    proposal_source_kind=proposal_source_kind,
                    proposal_version=proposal_version,
                    stored_module=stored_module,
                    producer_principal_id=producer["principal_id"],
                    target_identity_key=target_identity_key)
                return raced
            self._source_refusal_audit(
                principal=producer,
                detail_ref=(
                    "SS3.5:register_proposal:"
                    "unique-conflict-unresolved"))
            raise CmdContractError(
                "proposal registration hit a uniqueness conflict that "
                "does not resolve to the same ExactProposalKey "
                "(SS10.2); refusal audited")
        except CmdContractError as exc:
            # Round-5 group 11: a malformed stored exact key (the
            # lookup inside the lock refuses it) leaves an audit
            # row instead of escaping bare.  Round-6 supplement
            # item 4: the determination is structural (isinstance
            # of _MalformedStoredKeyError), not a substring match
            # on the error text.
            if isinstance(exc, _MalformedStoredKeyError):
                self._source_refusal_audit(
                    principal=producer,
                    detail_ref=(
                        "SS3.5:register_proposal:stored-key-malformed"))
            raise

    def _find_proposal_by_exact_key(self, exact_key: ExactProposalKey):
        """Full-triple ExactProposalKey lookup (round-2 item 29).

        Round 1 queried (env, proposal_id, pinned) only, so a second
        producer reusing a proposal_id collided falsely.  The stored
        exact_proposal_key JSONB carries the full triple; match on all
        three components.

        Round-4 group 9: every candidate's stored key is shape-checked
        (exactly the three components, all non-empty strings); a
        malformed stored key is a consistency violation, never a
        silent non-match -- the DB-side whole-JSON unique index and
        shape CHECK (fresh schemas) are the physical counterparts.
        """
        candidates = self._store.fetch_rows(
            "proposal_registration",
            {"environment_binding_digest": self._binding.binding_digest,
             "proposal_id": exact_key.proposal_id})
        for cand in candidates:
            stored = cand.get("exact_proposal_key")
            if not isinstance(stored, dict) or \
                    set(stored.keys()) != {
                        "producer_module_or_source", "proposal_id",
                        "pinned_version_ref"} or \
                    any(not isinstance(stored[k], str) or not stored[k]
                        for k in stored):
                raise _MalformedStoredKeyError(
                    "stored exact_proposal_key is malformed (must be "
                    "exactly the three non-empty string components); "
                    f"registration {cand.get('registration_id')} "
                    "(SS10.2, round-4 group 9)")
            if stored.get("producer_module_or_source") == \
                    exact_key.producer_module_or_source and \
                    stored.get("proposal_id") == exact_key.proposal_id and \
                    stored.get("pinned_version_ref") == \
                    exact_key.pinned_version_ref:
                return cand
        return None

    @staticmethod
    def _check_proposal_reuse(existing: dict, *, proposal_digest: str,
                              proposal_kind: str, proposal_source_kind: str,
                              proposal_version: int,
                              stored_module: str | None,
                              producer_principal_id: str,
                              target_identity_key: str | None) -> None:
        """Same exact key, ALL registered facts must agree (item 29);
        round 1 compared the digest only."""
        mismatches = []
        if existing["proposal_digest"] != proposal_digest:
            mismatches.append("proposal_digest")
        if existing["proposal_kind"] != proposal_kind:
            mismatches.append("proposal_kind")
        if existing["proposal_source_kind"] != proposal_source_kind:
            mismatches.append("proposal_source_kind")
        # Round-5 group 9: strict int comparison -- round 4 coerced
        # with int(), so 1.9 / "1" replayed against a stored 1; a
        # stored non-int (a planted row) mismatches outright.
        if type(existing["proposal_version"]) is not int or \
                existing["proposal_version"] != proposal_version:
            mismatches.append("proposal_version")
        if existing["producer_module"] != stored_module:
            mismatches.append("producer_module")
        if existing["producer_principal_id"] != producer_principal_id:
            mismatches.append("producer_principal_id")
        if existing["target_identity_key"] != target_identity_key:
            mismatches.append("target_identity_key")
        if mismatches:
            raise CmdContractError(
                "ExactProposalKey reused with different registered "
                f"facts: {mismatches} (SS10.2)")

    def _source_refusal_audit(self, *, principal: dict,
                              detail_ref: str) -> dict:
        """S1: source-class refusals at register_proposal / enqueue /
        register_draft leave an ADMISSION_REJECTION audit row (SS8.2),
        written by the entry's verified principal."""
        return self._failed_audit(
            command_id=None, attempt_id=None, attempt_kind="NONE",
            failure_class="ADMISSION_REJECTION",
            failure_code="PROPOSAL_SOURCE_REJECTED",
            failure_outcome="BLOCKED",
            failure_detail_ref=detail_ref,
            principal=principal, rollback_confirmed=True)

    def register_manual_proposal(self, *, command_kind: str, proposer: dict,
                                 physical_subject_ref: str,
                                 payload: dict, payload_digest: str,
                                 evidence_refs: tuple = ()) -> dict:
        proposer = self._verify(proposer, "MANUAL_PROPOSER")
        if command_kind not in MANUAL_PROPOSAL_KINDS:
            # Round-3 S1: this source-class refusal by a verified
            # proposer also leaves an ADMISSION_REJECTION audit row;
            # round 2 audited only the register_proposal / enqueue /
            # register_draft refusals.
            self._source_refusal_audit(
                principal=proposer,
                detail_ref="SS3.5:register_manual_proposal:kind-outside-six")
            raise CmdContractError(
                f"MANUAL_PROPOSAL does not allow {command_kind} (SS3.5.1); "
                f"the closed licence is {sorted(MANUAL_PROPOSAL_KINDS)}"
            )
        require_sha256_hex(payload_digest, "payload_digest")
        # Round-2 item 27: SS3.5.1 evidence_refs is a non-empty,
        # ascending, de-duplicated ref set; round 1 did not carry the
        # field at all.  Round-4 group 8: the refs pass the strict
        # tuple/list[str] element check first (a plain string used to
        # be exploded into a character set by set()).
        refs = _strict_refs(evidence_refs, "evidence_refs")
        if len(refs) < 1:
            raise CmdContractError(
                "ManualProposal evidence_refs must be non-empty "
                "(SS3.5.1); fail-closed")
        row = {
            "manual_proposal_id": _uid("mprop"),
            "environment_binding_digest": self._binding.binding_digest,
            "command_kind": command_kind,
            "proposer_principal_id": proposer["principal_id"],
            "proposer_principal_kind": proposer["principal_kind"],
            "proposer_verified_identity_ref": proposer["identity_registration_id"],
            "physical_subject_ref": physical_subject_ref,
            "payload": payload,
            "payload_digest": payload_digest,
            "evidence_refs": list(refs),
            "created_at": _now(),
        }
        self._store.insert_row("manual_proposal", row)
        return row

    def _proposal_for(self, proposal_ref: str) -> dict:
        proposal = self._store.fetch_one(
            "proposal_registration", {"registration_id": proposal_ref})
        if proposal is None:
            raise CmdContractError(f"unknown proposal {proposal_ref}")
        if proposal["environment_binding_digest"] != \
                self._binding.binding_digest:
            raise CmdContractError(
                "proposal belongs to a different environment binding")
        return proposal

    # -- stage 1b: enqueue (SS10.1 / SS10.3 / SS10.6 / SS10.7.1 subset) -----

    def _queue_event(self, *, queue_version_id: str, theme_id: str | None,
                     event_kind: str, actor: dict,
                     held_diagnostics: tuple = (),
                     linked_record_kind: str | None = None,
                     linked_record_ref: str | None = None,
                     prior_queue_version_id: str | None = None,
                     requeue_reason: str | None = None) -> dict:
        _closed(event_kind, QUEUE_EVENT_KINDS, "event_kind")
        fields = {
            "event_id": _uid("qev"),
            "environment_binding_digest": self._binding.binding_digest,
            "queue_version_id": queue_version_id,
            "theme_id": theme_id,
            "event_kind": event_kind,
            "actor_principal_id": actor["principal_id"],
            "actor_principal_kind": actor["principal_kind"],
            "actor_verified_identity_ref": actor["identity_registration_id"],
            "held_diagnostics": tuple(held_diagnostics),
            "linked_record_kind": linked_record_kind,
            "linked_record_ref": linked_record_ref,
            "prior_queue_version_id": prior_queue_version_id,
            "requeue_reason": requeue_reason,
            "occurred_at": _now(),
        }
        fields["event_digest"] = sha256_hex(canonical_encode(
            tuple(sorted((k, v) for k, v in fields.items()
                          if k != "event_digest"))))
        row = dict(fields)
        row["held_diagnostics"] = list(held_diagnostics)
        self._store.insert_row("queue_version_event", row)
        return fields

    def derive_queue_state(self, queue_version_id: str) -> tuple[str, str | None]:
        events = self._store.fetch_rows(
            "queue_version_event", {"queue_version_id": queue_version_id},
            order_by="seq",
        )
        if not events:
            raise CmdContractError(f"no queue events for {queue_version_id}")
        state = None
        held = None
        for event in events:
            kind = event["event_kind"]
            if kind == "ENQUEUED_PENDING":
                state, held = "PENDING_REVIEW", None
            elif kind == "ENQUEUED_HELD":
                state = "HELD_FOR_REVIEW"
                held = primary_held_diagnostic(event["held_diagnostics"])
            elif kind == "ANALYST_CONFIRMED":
                state, held = "REVIEW_CONFIRMED", None
            elif kind == "ANALYST_REJECTED":
                state, held = "ANALYST_REJECTED", None
            elif kind == "HELD_RELEASED_TO_PRIOR_STATE":
                # held_from_state is frozen to PENDING_REVIEW (SS10.7.1).
                state, held = "PENDING_REVIEW", None
            elif kind == "MARKED_NOT_SELECTED":
                state, held = "NOT_SELECTED", None
            elif kind in ("OWNER_APPROVED", "OWNER_APPROVED_DIRECT"):
                state, held = "OWNER_APPROVED", None
            elif kind == "OWNER_NOT_APPROVED":
                state, held = "OWNER_NOT_APPROVED", None
            elif kind == "OWNER_CONFIRMED_R2_FADE_CANDIDATE":
                # SS10.7.1 (round-2 item 6): the event is terminal for
                # its generation; the derived state awaits the separate
                # R1 promotion path, which stays closed in this slice.
                state, held = "R2_CANDIDATE_CONFIRMED_AWAITING_R1", None
            elif kind == "WITHDRAWN":
                state, held = "WITHDRAWN", None
            elif kind == "COMMAND_APPLIED":
                state, held = "APPLIED", None
            elif kind == "COMMAND_BLOCKED_TERMINAL":
                state, held = "COMMAND_BLOCKED", None
            else:  # pragma: no cover - closed set guarded at write time
                raise CmdContractError(f"unknown queue event kind {kind}")
        return state, held

    def _bound_review_ref(self, queue_version_id: str) -> str | None:
        """The unique effective review_id for a queue version (SS3.6)."""
        events = self._store.fetch_rows(
            "queue_version_event",
            {"queue_version_id": queue_version_id,
             "event_kind": "ANALYST_CONFIRMED"})
        if not events:
            return None
        return events[-1]["linked_record_ref"]

    def _latest_queue_version(self, proposal_ref: str,
                              proposal_version: int) -> dict:
        rows = self._store.fetch_rows(
            "queue_version_registration",
            {"proposal_ref": proposal_ref,
             "proposal_version": proposal_version,
             "environment_binding_digest": self._binding.binding_digest},
            order_by="queue_generation")
        if not rows:
            raise CmdContractError(
                f"no queue version for {proposal_ref} v{proposal_version}")
        return rows[-1]

    def _sibling_diagnostics(self, theme_id: str | None,
                             exclude_queue_version_id: str | None = None
                             ) -> list[str]:
        """SS10.7.1 sibling-state diagnostics for one theme.

        Round-4 group 10: theme_id may be None (a themeless
        Root-conflict generation requeued by the CAS stage); the
        store's fetch now renders a None filter as IS NULL, so the
        sibling set is the other themeless generations instead of
        round 3's "= NULL" query that could never match any row.

        Shared by the initial enqueue and by the CAS-conflict requeue
        (round-2 item 9: a requeued generation's first event is judged
        by the same sibling diagnosis, not hard-wired to PENDING).
        Round-2 item 7: the already-rejected set contains BOTH
        ANALYST_REJECTED and OWNER_NOT_APPROVED siblings; both map to
        REJECTED_REAPPEARANCE.
        """
        diagnostics: list[str] = []
        siblings = self._store.fetch_rows(
            "queue_version_registration",
            {"theme_id": theme_id,
             "environment_binding_digest": self._binding.binding_digest})
        for sibling in siblings:
            if sibling["queue_version_id"] == exclude_queue_version_id:
                continue
            state, _ = self.derive_queue_state(sibling["queue_version_id"])
            if state in ("PENDING_REVIEW", "REVIEW_CONFIRMED",
                         "HELD_FOR_REVIEW"):
                diagnostics.append("VERSION_COEXISTENCE")
            elif state in ("OWNER_APPROVED", "APPLIED"):
                diagnostics.append("APPROVED_OR_APPLIED_COEXISTENCE")
            elif state in ("ANALYST_REJECTED", "OWNER_NOT_APPROVED"):
                diagnostics.append("REJECTED_REAPPEARANCE")
        return diagnostics

    def enqueue(self, *, command_kind: str, proposal_ref: str,
                proposal_version: int, proposal_digest: str, actor: dict,
                root_identity_refs: tuple = (),
                subject_key_parts: dict | None = None) -> dict:
        actor = self._verify(actor, "CMD_DRAFT_BUILDER")
        _closed(command_kind, COMMAND_KINDS, "command_kind")
        if command_kind == "CHANGE_SCOPE":
            # S1: source-class refusal leaves an admission audit row.
            self._source_refusal_audit(
                principal=actor, detail_ref="SS3.5:enqueue:CHANGE_SCOPE")
            raise CmdContractError(
                "CHANGE_SCOPE has no enqueue path (UB-09, SS3.5); "
                "fail-closed")
        proposal = self._proposal_for(proposal_ref)
        if proposal["proposal_source_kind"] == "OP_OPINION":
            # Round-2 item 1: opinions are refused at enqueue
            # explicitly (S1 audit first).
            self._source_refusal_audit(
                principal=actor, detail_ref="SS3.5:enqueue:OP_OPINION")
            raise CmdContractError(
                "OP_OPINION registrations hold an opinion only and "
                "have no enqueue path (SS3.5)")
        if proposal["resolved_command_kind"] != command_kind:
            # Round-3 S1: a resolved-kind mismatch at enqueue is a
            # source-class refusal by a verified actor and leaves an
            # ADMISSION_REJECTION audit row; round 2 raised bare.
            self._source_refusal_audit(
                principal=actor,
                detail_ref="SS3.5:enqueue:resolved-kind-mismatch")
            raise CmdContractError(
                f"SS3.5 resolves proposal {proposal_ref} to "
                f"{proposal['resolved_command_kind']}, not {command_kind}")
        if proposal["source_blocked_reason"]:
            self._source_refusal_audit(
                principal=actor,
                detail_ref="SS3.5:enqueue:source-blocked")
            raise CmdContractError(
                f"proposal {proposal_ref} is source-blocked: "
                f"{proposal['source_blocked_reason']}")
        if type(proposal_version) is not int:
            # Round-6 group 5: strict int at this entry too -- the
            # int() coercion let "1" alias version 1 and 1.9 round
            # into a version-2 row; the refusal is audited like the
            # sibling entries' type refusals.
            self._source_refusal_audit(
                principal=actor,
                detail_ref="SS3.5:enqueue:proposal-version-type")
            raise CmdContractError(
                "proposal_version must be an int, got "
                f"{type(proposal_version).__name__} "
                f"{proposal_version!r} (SS3.5, round-6 group 5); "
                "refusal audited")
        if proposal["proposal_digest"] != proposal_digest or \
                proposal["proposal_version"] != proposal_version:
            raise CmdContractError(
                "enqueue facts do not match the registered proposal")
        # Round-4 group 10: root_identity_refs is strictly a
        # tuple/list of non-empty strings; any other shape escaped as
        # a bare TypeError or was silently coerced before.
        # Round-7 supplement item 3 (comment 7840250862): the strict
        # shape check runs BEFORE the ESTABLISH empty-Root check
        # below -- rounds 1-6 evaluated tuple(root_identity_refs)
        # first, so root_identity_refs=123 raised a bare TypeError
        # at the empty check before the shape check could refuse it.
        if not isinstance(root_identity_refs, (tuple, list)) or \
                any(not isinstance(r, str) or not r
                    for r in root_identity_refs):
            raise CmdContractError(
                "root_identity_refs must be a tuple/list of non-empty "
                "string refs (SS10.4, round-4 group 10)")
        root_identity_refs = tuple(root_identity_refs)
        if command_kind == "ESTABLISH_MAINLINE" and \
                not root_identity_refs:
            # Round-2 item 30 (companion): an ESTABLISH enqueue with an
            # empty Root set is refused outright.
            raise CmdContractError(
                "ESTABLISH_MAINLINE enqueue requires a non-empty "
                "root_identity_refs set (SS10.4); empty Root refused")
        if subject_key_parts is not None and \
                not isinstance(subject_key_parts, dict):
            # Round-6 group 10: the parts CONTAINER shape is checked
            # before any part content -- dict(subject_key_parts)
            # silently coerced a list of pairs and escaped a bare
            # ValueError on a string.
            raise CmdContractError(
                "subject_key_parts must be a dict of subject "
                "components, got "
                f"{type(subject_key_parts).__name__} (SS10.3, "
                "round-6 group 10)")
        parts = dict(subject_key_parts or {})
        # Round-7 supplement item 4 (comment 7840250862): the parts
        # KEYS are checked before any part content -- rounds 1-6
        # checked only that the container was a dict, so a dict
        # carrying an int key passed every part check and escaped
        # as a bare TypeError (keywords must be strings) when the
        # parts were splatted into review_subject_key.
        if any(type(_k) is not str for _k in parts):
            raise CmdContractError(
                "subject_key_parts keys must all be strings, got "
                f"{sorted(type(_k).__name__ for _k in parts)} "
                "(SS10.3, round-7 supplement item 4)")
        # Round-5 group 10: subject part TYPES are checked BEFORE
        # the subject key is built.  Round 4 let a list-typed string
        # part flow into the digest as its canonicalised form (a
        # collision surface against a genuine string part), an
        # unhashable part escape review_subject_key as a bare
        # TypeError, and a scalar string in a list part be iterated
        # character by character.
        # Round-6 group 10: the type-checked set is the set
        # review_subject_key actually READS.  Round 5 checked nine
        # part names no code path reads, while the read parts went
        # unchecked -- an int mainline_id and the string "123"
        # minted two themes around the HELD gate, and an unhashable
        # part escaped review_subject_key as a bare TypeError.
        for _part_name in ("mainline_id", "identity_cycle_id",
                           "previous_identity_cycle_id",
                           "previous_exit_event_id", "annotation_kind",
                           "target_tenure_id", "previous_tenure_id",
                           "qualification_key",
                           "previous_qualification_segment_id",
                           "target_qualification_segment_id",
                           "original_effect_target_ref",
                           "target_object_kind", "target_object_key",
                           "original_record_ref", "correction_kind",
                           "previous_correction_ref"):
            if _part_name in parts and parts[_part_name] is not None \
                    and (type(parts[_part_name]) is not str
                         or not parts[_part_name]):
                # Round-7 item 6 (comment 7840228757): the scalar
                # non-empty rule is pinned here too -- rounds 1-6
                # type-checked the scalar parts but let an empty
                # string (mainline_id="") mint a subject key.
                raise CmdContractError(
                    f"subject_key_parts[{_part_name!r}] must be a "
                    f"non-empty str, got "
                    f"{type(parts[_part_name]).__name__} "
                    f"{parts[_part_name]!r} (SS10.3, round-5 "
                    "group 10 / round-7 item 6)")
        for _part_name in ("canonical_member_root_ids",
                           "group_member_subject_keys"):
            if _part_name in parts and parts[_part_name] is not None:
                _pv = parts[_part_name]
                if not isinstance(_pv, (tuple, list)):
                    raise CmdContractError(
                        f"subject_key_parts[{_part_name!r}] must be "
                        "a tuple/list of refs, got "
                        f"{type(_pv).__name__} (SS10.3, round-5 "
                        "group 10)")
        if "canonical_member_root_ids" in parts and \
                parts["canonical_member_root_ids"] is not None:
            if any(type(_e) is not str or not _e
                   for _e in parts["canonical_member_root_ids"]):
                raise CmdContractError(
                    "subject_key_parts['canonical_member_root_ids'] "
                    "elements must be non-empty strings (SS10.3, "
                    "round-5 group 10)")
        # Round-6 group 10 (continued): group_member_subject_keys
        # elements are subject keys themselves (a non-empty string,
        # or a key tuple/list of non-empty strings / None);
        # role_type is read through its enum value when it carries
        # one; expected_parent_scope_version is read as an int.
        if "group_member_subject_keys" in parts and \
                parts["group_member_subject_keys"] is not None:
            for _e in parts["group_member_subject_keys"]:
                if type(_e) is str:
                    if not _e:
                        raise CmdContractError(
                            "subject_key_parts["
                            "'group_member_subject_keys'] elements "
                            "must be non-empty subject keys "
                            "(SS10.3, round-6 group 10)")
                elif type(_e) is tuple:
                    # Round-7 item 6 (comment 7840228757): element
                    # tuples must be non-empty -- an empty tuple
                    # passed the component scan in rounds 1-6 and
                    # entered the group key as an empty member.
                    if not _e:
                        raise CmdContractError(
                            "subject_key_parts["
                            "'group_member_subject_keys'] element "
                            "tuples must be non-empty subject keys "
                            "(SS10.3, round-7 item 6)")
                    if any(_c is not None and
                           (type(_c) is not str or not _c)
                           for _c in _e):
                        raise CmdContractError(
                            "subject_key_parts["
                            "'group_member_subject_keys'] element "
                            "keys must hold non-empty strings or "
                            "None (SS10.3, round-6 group 10)")
                else:
                    # Round-7 item 6: a LIST element is refused
                    # here.  Rounds 1-6 admitted tuple OR list, and
                    # the list flowed into review_subject_key's
                    # CORRECT_FORMAL_HISTORY branch, where set()
                    # raised a bare TypeError (unhashable) with no
                    # audit.  Elements are str or tuple only.
                    raise CmdContractError(
                        "subject_key_parts["
                        "'group_member_subject_keys'] elements "
                        "must be subject keys (str or key tuple), "
                        f"got {type(_e).__name__} (SS10.3, "
                        "round-6 group 10 / round-7 item 6)")
        if "role_type" in parts and parts["role_type"] is not None:
            _rt = parts["role_type"]
            _rt_value = _rt.value if hasattr(_rt, "value") else _rt
            if type(_rt_value) is not str:
                raise CmdContractError(
                    "subject_key_parts['role_type'] must resolve to "
                    f"a str, got {type(_rt_value).__name__} "
                    "(SS10.3, round-6 group 10)")
        if "expected_parent_scope_version" in parts and \
                parts["expected_parent_scope_version"] is not None and \
                type(parts["expected_parent_scope_version"]) is not int:
            raise CmdContractError(
                "subject_key_parts['expected_parent_scope_version'] "
                "must be an int, got "
                f"{type(parts['expected_parent_scope_version']).__name__} "
                "(SS10.3, round-6 group 10)")
        if command_kind == "ESTABLISH_MAINLINE":
            parts.setdefault("canonical_member_root_ids",
                             root_identity_refs)
            # Round-4 group 10: the Root set has ONE source.  Round 3
            # used setdefault, so a caller-supplied
            # canonical_member_root_ids that DIFFERED from
            # root_identity_refs was silently honoured for the
            # subject key while the parameter drove the conflict
            # scan -- the two could diverge without any error.
            parts_roots = parts["canonical_member_root_ids"]
            if not isinstance(parts_roots, (tuple, list)) or \
                    tuple(sorted(set(parts_roots))) != \
                    tuple(sorted(set(root_identity_refs))):
                raise CmdContractError(
                    "subject_key_parts canonical_member_root_ids "
                    "must equal root_identity_refs exactly (as a "
                    "set); the Root set has a single source "
                    "(SS10.3 / SS10.4, round-4 group 10)")
        key = review_subject_key(command_kind, **parts)
        key_digest = subject_key_digest(key)
        # Round-2 items 19/21: theme creation, sibling diagnosis, the
        # queue-version row and its first event all run inside ONE
        # transaction under the SS5.5 environment single lock, with the
        # state checks performed inside the lock.  Round 1 created the
        # theme outside the transaction and checked state lock-free.
        with self._store.transaction():
            self._store.acquire_environment_lock(
                environment_lock_key(self._binding.binding_digest))
            # Round-4 group 10: a Root-conflict generation belongs to
            # no theme (theme_id NULL) and has no theme row to replay
            # through; round 3 fell into the fresh-theme branch on
            # re-enqueue and inserted a SECOND conflict generation
            # (or collided on the generation uniqueness).  An
            # existing themeless generation for this
            # (proposal, version) replays idempotently.
            prior_versions = self._store.fetch_rows(
                "queue_version_registration",
                {"proposal_ref": proposal_ref,
                 "proposal_version": proposal_version,
                 "environment_binding_digest":
                 self._binding.binding_digest})
            null_versions = [r for r in prior_versions
                             if r["theme_id"] is None]
            if null_versions:
                latest_null = max(
                    null_versions,
                    key=lambda r: int(r["queue_generation"]))
                # Round-5 group 10: the themeless replay is NOT
                # unconditional.  Round 4 replayed on
                # (proposal, version) alone, so a call whose digest
                # differed -- or whose Root set no longer conflicts
                # with any registered theme -- still received the
                # old conflict generation as an idempotent replay.
                # The replay now requires a matching proposal_digest
                # AND, when this call carries a Root set, a FRESH
                # ROOT_CONFLICT against the registered themes.
                if latest_null["proposal_digest"] != proposal_digest:
                    raise CmdContractError(
                        "themeless replay refused: proposal_digest "
                        "does not match the existing themeless "
                        "generation (SS10.4, round-5 group 10)")
                if latest_null["subject_key_digest"] != key_digest:
                    # Round-6 group 10: the replay also compares
                    # the SUBJECT.  Round 5 compared only the digest
                    # and the fresh-conflict set, so the same
                    # proposal re-enqueued under a different subject
                    # received the old themeless generation.
                    raise CmdContractError(
                        "themeless replay refused: subject does "
                        "not match the existing themeless "
                        "generation (SS10.4, round-6 group 10)")
                if not root_identity_refs:
                    raise CmdContractError(
                        "themeless replay refused: an empty Root "
                        "set cannot replay a Root-conflict "
                        "generation and must not skip the conflict "
                        "check (SS10.4, round-6 group 10)")
                if root_identity_refs:
                    others = self._store.fetch_rows(
                        "queue_theme_registration",
                        {"environment_binding_digest":
                         self._binding.binding_digest})
                    mine = set(root_identity_refs)
                    if not any(mine.intersection(
                            _persisted_theme_root_set(
                                other["root_identity_refs"]))
                            for other in others):
                        raise CmdContractError(
                            "themeless replay refused: this call's "
                            "Root set no longer conflicts with any "
                            "registered theme, so the old conflict "
                            "generation is not this call's replay "
                            "(SS10.4, round-5 group 10)")
                state, _ = self.derive_queue_state(
                    latest_null["queue_version_id"])
                return {"queue_version_id":
                        latest_null["queue_version_id"],
                        "theme_id": None, "state": state,
                        "idempotent_replay": True}
            theme = self._store.fetch_one(
                "queue_theme_registration",
                {"environment_binding_digest": self._binding.binding_digest,
                 "subject_key_digest": key_digest},
            )
            diagnostics: list[str] = []
            if theme is None:
                # Root intersection subset: another theme whose
                # registered Root set intersects this proposal's Root
                # set (SS10.4 full grid is slice 2; registered-theme
                # intersection is the skeleton part).
                if root_identity_refs:
                    others = self._store.fetch_rows(
                        "queue_theme_registration",
                        {"environment_binding_digest":
                         self._binding.binding_digest},
                    )
                    mine = set(root_identity_refs)
                    for other in others:
                        if mine.intersection(
                                _persisted_theme_root_set(
                                    other["root_identity_refs"])):
                            diagnostics.append("ROOT_CONFLICT")
                            break
                if "ROOT_CONFLICT" in diagnostics:
                    # Round-2 item 30: a Root-conflict (or multi-theme)
                    # enqueue belongs to no theme -- theme_id stays
                    # None on the registration and on its first event;
                    # round 1 created a fresh theme row anyway.
                    theme_id = None
                else:
                    theme_id = _uid("theme")
                    self._store.insert_row("queue_theme_registration", {
                        "theme_id": theme_id,
                        "environment_binding_digest":
                            self._binding.binding_digest,
                        "subject_key_digest": key_digest,
                        "subject_key": {"parts": [str(p) for p in key]},
                        "root_identity_refs": list(root_identity_refs),
                        "group_member_subject_keys": [],
                        "registered_at": _now(),
                    })
            else:
                theme_id = theme["theme_id"]
                # Round-5 group 10: before the same-(proposal,
                # version) replay on an existing theme, THIS call's
                # Root set is compared with the theme's registered
                # Root set.  Round 4 returned the replay
                # unconditionally, so an enqueue carrying a
                # different (even disjoint) Root set was answered
                # with the old theme's generation.
                if set(_persisted_theme_root_set(
                        theme["root_identity_refs"])) != \
                        set(root_identity_refs):
                    raise CmdContractError(
                        "enqueue Root set does not match the "
                        "registered Root set of the existing theme "
                        f"{theme_id} for this subject key "
                        "(SS10.3 / SS10.4, round-5 group 10)")
                siblings = self._store.fetch_rows(
                    "queue_version_registration",
                    {"theme_id": theme_id,
                     "environment_binding_digest":
                     self._binding.binding_digest})
                for sibling in siblings:
                    if sibling["proposal_ref"] == proposal_ref and \
                            sibling["proposal_version"] == \
                            proposal_version:
                        latest = self._latest_queue_version(
                            proposal_ref, proposal_version)
                        state, _ = self.derive_queue_state(
                            latest["queue_version_id"])
                        return {"queue_version_id":
                                latest["queue_version_id"],
                                "theme_id": theme_id, "state": state,
                                "idempotent_replay": True}
                diagnostics = self._sibling_diagnostics(theme_id)
                # Round-4 group 10: the Root-intersection conflict
                # check covers the theme-EXISTS branch too.  Round 3
                # ran it only when creating a fresh theme, so an
                # enqueue landing on an existing theme never noticed
                # its Root set intersecting ANOTHER theme's.
                if root_identity_refs:
                    others = self._store.fetch_rows(
                        "queue_theme_registration",
                        {"environment_binding_digest":
                         self._binding.binding_digest})
                    mine = set(root_identity_refs)
                    for other in others:
                        if other["theme_id"] == theme_id:
                            continue
                        if mine.intersection(
                                _persisted_theme_root_set(
                                    other["root_identity_refs"])):
                            if "ROOT_CONFLICT" not in diagnostics:
                                diagnostics.append("ROOT_CONFLICT")
                            break
            queue_version_id = _uid("qver")
            primary = primary_held_diagnostic(diagnostics)
            self._store.insert_row("queue_version_registration", {
                "queue_version_id": queue_version_id,
                "theme_id": theme_id,
                "environment_binding_digest": self._binding.binding_digest,
                "proposal_ref": proposal_ref,
                "proposal_version": proposal_version,
                "proposal_digest": proposal_digest,
                "subject_key_digest": key_digest,
                "queue_generation": 1,
                "prior_queue_version_id": None,
                "requeue_reason": None,
                "registered_at": _now(),
            })
            if primary is not None:
                self._queue_event(
                    queue_version_id=queue_version_id, theme_id=theme_id,
                    event_kind="ENQUEUED_HELD", actor=actor,
                    held_diagnostics=tuple(diagnostics))
                state = "HELD_FOR_REVIEW"
            else:
                self._queue_event(
                    queue_version_id=queue_version_id, theme_id=theme_id,
                    event_kind="ENQUEUED_PENDING", actor=actor)
                state = "PENDING_REVIEW"
        return {"queue_version_id": queue_version_id, "theme_id": theme_id,
                "state": state, "held_diagnostic": primary,
                "idempotent_replay": False}

    # -- stage 2: analyst review (SS3.6 unique-effective rule) ---------------

    def submit_review(self, *, proposal_ref: str, proposal_version: int,
                      proposal_digest: str, decision: str, reviewer: dict,
                      evidence_refs: tuple = ()) -> dict:
        reviewer = self._verify(reviewer, "ANALYST_REVIEWER")
        _closed(decision, REVIEW_DECISIONS, "review_decision")
        # Round-2 item 27: SS3.6 review_evidence_refs is a non-empty,
        # ascending, de-duplicated ref set; round 1 let an empty tuple
        # through.  Round-4 group 8: strict tuple/list[str] element
        # check first (same helper as ManualProposal evidence_refs).
        refs = _strict_refs(evidence_refs, "review_evidence_refs")
        if len(refs) < 1:
            raise CmdContractError(
                "review_evidence_refs must be non-empty (SS3.6); "
                "fail-closed")
        if type(proposal_version) is not int:
            # Round-6 group 5: strict int at this entry too, with
            # the same ADMISSION_REJECTION audit shape.
            self._source_refusal_audit(
                principal=reviewer,
                detail_ref="SS3.5:submit_review:proposal-version-type")
            raise CmdContractError(
                "proposal_version must be an int, got "
                f"{type(proposal_version).__name__} "
                f"{proposal_version!r} (SS3.5, round-6 group 5); "
                "refusal audited")
        proposal = self._proposal_for(proposal_ref)
        # Round-5 group 11 (comment 7838017353): submit_review held
        # none of the OP_OPINION / source-blocked / CHANGE_SCOPE
        # checks the other entries enforce, so a queue version
        # PLANTED directly against an opinion, a source-blocked
        # proposal, or a CHANGE_SCOPE proposal could harvest an
        # ANALYST_CONFIRMED here.  The three checks now run at this
        # entry too, each leaving an ADMISSION_REJECTION audit row.
        # Round-6 supplement item 4 (comment 7839640833): the three
        # checks run BEFORE the digest / same-subject / probe-kind
        # exits below -- those exits carry no audit, so a planted
        # proposal hitting one of them first was refused with the
        # S1 audit surface incomplete.
        if proposal["proposal_source_kind"] == "OP_OPINION":
            self._source_refusal_audit(
                principal=reviewer,
                detail_ref="SS3.5:submit_review:OP_OPINION")
            raise CmdContractError(
                "OP_OPINION registrations hold an opinion only and "
                "have no review path (SS3.5); refusal audited")
        if proposal["source_blocked_reason"]:
            self._source_refusal_audit(
                principal=reviewer,
                detail_ref="SS3.5:submit_review:source-blocked")
            raise CmdContractError(
                f"proposal {proposal_ref} is source-blocked: "
                f"{proposal['source_blocked_reason']}; refusal "
                "audited")
        if proposal["resolved_command_kind"] == "CHANGE_SCOPE":
            self._source_refusal_audit(
                principal=reviewer,
                detail_ref="SS3.5:submit_review:CHANGE_SCOPE")
            raise CmdContractError(
                "CHANGE_SCOPE review entry is permanently BLOCKED "
                "(SS3.5 / SS10.7.1); refusal audited")
        if proposal["proposal_digest"] != proposal_digest:
            raise CmdContractError("review digest does not match proposal")
        if proposal["producer_principal_id"] == reviewer["principal_id"]:
            raise CmdContractError(
                "proposer and reviewer must be different physical "
                "subjects (SS3.5.1 / SS3.6)")
        if proposal["resolved_command_kind"] in _PROBE_KINDS and \
                decision == "CONFIRMED":
            raise CmdContractError(
                f"{proposal['resolved_command_kind']} review-confirm "
                "entry is permanently BLOCKED (SS3.5 / SS10.7.1); the "
                "probe draft never reaches REVIEW_CONFIRMED and no "
                "approval is burned")
        fields = {
            "proposal_digest": proposal_digest,
            "proposal_ref": proposal_ref,
            "proposal_version": proposal_version,
            "review_decision": decision,
            "review_evidence_refs": refs,
            "review_id": _uid("rev"),
            "reviewed_at": _now(),
            "reviewer_principal_id": reviewer["principal_id"],
            "reviewer_principal_kind": reviewer["principal_kind"],
            "reviewer_verified_identity_ref": reviewer["identity_registration_id"],
        }
        digest = digest_of("AnalystReviewRecord", fields)
        row = dict(fields)
        row["environment_binding_digest"] = self._binding.binding_digest
        row["review_evidence_refs"] = list(refs)
        row["review_digest"] = digest
        # Round-2 item 21: the queue-state check moves INSIDE the
        # locked write transaction; round 1 derived state lock-free
        # before opening the transaction.
        with self._store.transaction():
            self._store.acquire_environment_lock(
                environment_lock_key(self._binding.binding_digest))
            qv = self._latest_queue_version(proposal_ref, proposal_version)
            state, _ = self.derive_queue_state(qv["queue_version_id"])
            if state != "PENDING_REVIEW":
                raise CmdContractError(
                    f"review requires queue state PENDING_REVIEW, got "
                    f"{state} (SS10.7.1)")
            self._store.insert_row("analyst_review_record", row)
            self._queue_event(
                queue_version_id=qv["queue_version_id"],
                theme_id=qv["theme_id"],
                event_kind="ANALYST_CONFIRMED" if decision == "CONFIRMED"
                else "ANALYST_REJECTED",
                actor=reviewer, linked_record_kind="ANALYST_REVIEW",
                linked_record_ref=fields["review_id"])
        return row

    # -- stage 3a: draft registration (SS3.1 / SS3.1.1) ----------------------

    def register_draft(self, *, draft_fields: dict, builder: dict) -> dict:
        builder = self._verify(builder, "CMD_DRAFT_BUILDER")
        _pv = draft_fields.get("proposal_version") \
            if isinstance(draft_fields, dict) else None
        if type(_pv) is not int:
            # Round-6 group 5: strict int at this entry too -- the
            # in-lock int() comparison let "1" alias version 1 and
            # 1.9 round into a version-2 draft row.  The refusal
            # leaves an ADMISSION_REJECTION audit, consistent with
            # the proposal_kind type refusal at register_proposal.
            self._source_refusal_audit(
                principal=builder,
                detail_ref="SS3.5:register_draft:"
                           "proposal-version-type")
            raise CmdContractError(
                "proposal_version must be an int, got "
                f"{type(_pv).__name__} (SS3.5, round-6 group 5); "
                "refusal audited")
        from core.contracts.cmd import DIGEST_KEY_SETS
        included, excluded = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
        full_keys = tuple(included) + tuple(excluded)
        if set(draft_fields.keys()) != set(full_keys):
            raise CmdContractError(
                "CommandDraft requires the full 36-field set (SS3.1); "
                f"missing={sorted(set(full_keys) - set(draft_fields))} "
                f"extra={sorted(set(draft_fields) - set(full_keys))}")
        if draft_fields["submitter_principal_id"] != builder["principal_id"] \
                or draft_fields["submitter_principal_kind"] != \
                "CMD_DRAFT_BUILDER" \
                or draft_fields["submitter_verified_identity_ref"] != \
                builder["identity_registration_id"]:
            raise CmdContractError(
                "draft submitter fields must equal the verified builder "
                "identity (SS3.1); self-declared submitters are rejected")
        # Round-4 group 11: the OP_OPINION and source-blocked checks
        # run at this entry too, BEFORE the digest and every other
        # content validation, and each refusal leaves an
        # ADMISSION_REJECTION audit row.  Round 3 audited only the
        # resolved-kind mismatch here, so a draft built on an opinion
        # or a source-blocked proposal was refused bare (or only
        # later, inside the transaction, where an audit would roll
        # back with it).
        _src_proposal = self._proposal_for(draft_fields["proposal_ref"])
        if _src_proposal["proposal_source_kind"] == "OP_OPINION":
            self._source_refusal_audit(
                principal=builder,
                detail_ref="SS3.5:register_draft:OP_OPINION")
            raise CmdContractError(
                "OP_OPINION registrations hold an opinion only and "
                "have no draft path (SS3.5)")
        if _src_proposal["source_blocked_reason"]:
            self._source_refusal_audit(
                principal=builder,
                detail_ref="SS3.5:register_draft:source-blocked")
            raise CmdContractError(
                f"proposal {draft_fields['proposal_ref']} is "
                f"source-blocked: {_src_proposal['source_blocked_reason']}")
        command_kind = draft_fields["command_kind"]
        _closed(command_kind, COMMAND_KINDS, "command_kind")
        if command_kind == "CHANGE_SCOPE":
            # S1: source-class refusal leaves an admission audit row.
            self._source_refusal_audit(
                principal=builder,
                detail_ref="SS3.5:register_draft:CHANGE_SCOPE")
            raise CmdContractError(
                "CHANGE_SCOPE has no draft-registration path (UB-09, "
                "SS3.5 / SS5.4); only the pure payload shape check exists")
        # Round-2 item 28 + S3: the group-shape fail-closed test covers
        # EVERY group-dependency field.  Round 1's four-field test let
        # a draft carrying only in_group_dependency_refs (or a
        # catchup_locked draft) through as if it were a single draft.
        # Round-4 group 8: in_group_dependency_refs is strictly a
        # tuple/list of non-empty strings (an int escaped as a bare
        # TypeError from tuple(...) before), and a non-None
        # catchup_plan_ref joins the group-shape refusal (round 3
        # never looked at it at this entry).
        _igr = draft_fields["in_group_dependency_refs"]
        if not isinstance(_igr, (tuple, list)) or \
                any(not isinstance(x, str) or not x for x in _igr):
            raise CmdContractError(
                "in_group_dependency_refs must be a tuple/list of "
                "non-empty string refs (SS3.1, round-4 group 8)")
        if draft_fields["command_group_id"] is not None or \
                draft_fields["group_proposal_ref"] is not None or \
                draft_fields["member_order"] is not None or \
                draft_fields["member_proposal_ref"] is not None or \
                tuple(_igr) or \
                draft_fields["catchup_plan_ref"] is not None:
            raise CmdContractError(
                "group-shaped drafts are not constructible in slice 1 "
                "(SS3.2 group assembly is a later slice); fail-closed so "
                "no half-built group can reach approval")
        # Round-4 group 8: catchup_locked is a strict bool; round 3's
        # truthiness test let 1 / "yes" through as if False-safe or
        # raised nothing at all.
        if type(draft_fields["catchup_locked"]) is not bool:
            raise CmdContractError(
                "catchup_locked must be a strict bool, got "
                f"{type(draft_fields['catchup_locked']).__name__} "
                "(SS3.1, round-4 group 8)")
        if draft_fields["catchup_locked"]:
            raise CmdContractError(
                "catchup_locked drafts fail closed in slice 1 (SS3.3: "
                "a CatchupPlan-locked draft is BLOCKED; the catchup "
                "machinery is later-slice material)")
        # Round-4 group 6: parent_ledger_as_of, when present, must be
        # a timezone-aware datetime AT REGISTRATION.  Round 3 let a
        # plain string register (it is an excluded digest field, so
        # nothing downstream complained) and the value only failed
        # inside the CAS stage; the typed entry now refuses strings
        # and naive datetimes with a CmdContractError, and the
        # audited INVALID_PARENT_LEDGER_AS_OF finalisation remains
        # as the backstop for rows planted past this entry.
        # Round-5 ruling 2 (comment 7838017353): parent=None is
        # refused at this same gate -- SS3.1 fixes
        # parent_ledger_as_of NON-NULLABLE, so a missing parent is
        # not a legal draft state at all (round 4 registered it and
        # left the failure to the CAS stage).
        _parent = draft_fields["parent_ledger_as_of"]
        if _parent is None:
            raise CmdContractError(
                "parent_ledger_as_of is required and must not be "
                "None (SS3.1 non-nullable, round-5 ruling 2)")
        if not isinstance(_parent, datetime) or \
                _parent.tzinfo is None or \
                _parent.utcoffset() is None:
            raise CmdContractError(
                "parent_ledger_as_of must be a timezone-aware "
                f"datetime, got {_parent!r} (SS5.3, round-4 "
                "group 6)")
        # Round-5 group 6/8: the two refs fields pass a strict
        # SHAPE check at registration (no transformation -- the
        # caller's command_digest covers the fields as supplied).
        # Round 4 let a plain string register and the CAS stage
        # later iterated it character by character; an int element
        # escaped as a bare TypeError inside the lock.
        _check_refs_shape(draft_fields["known_prior_command_refs"],
                          "known_prior_command_refs")
        _check_refs_shape(
            draft_fields["prior_applied_dependency_refs"],
            "prior_applied_dependency_refs")
        # SS2.1 hard rule: command payloads are strictly forbidden from
        # self-filling any of the 14 UnifiedFormalRecordHeader fields or
        # a nested record_header key (write-side BLOCKED).
        from core.contracts.cmd import assert_payload_forbids_record_header
        assert_payload_forbids_record_header(draft_fields["typed_payload"])
        # Slice 2 (SS2.11.1, fix round item 3): a draft that CARRIES
        # expected_effect_specs must carry exactly the FULL
        # ExpectedEffectSpec derivation of its kind and typed_payload
        # -- expected_key / expected_object_id / typed_body /
        # body_digest included.  The draft-stage derivation is frozen
        # into the command digest, and the write-set stage recomputes
        # W_lock and requires exact equality.  A mismatched or
        # signature-only carried set is refused here, never silently
        # overwritten or upgraded.
        _carried_specs = draft_fields["expected_effect_specs"]
        if _carried_specs:
            try:
                _carried_full = normalize_effect_specs(_carried_specs)
            except CmdContractError:
                raise
            except (TypeError, ValueError, IndexError) as _exc:
                raise CmdContractError(
                    "expected_effect_specs must be SS2.11.1 "
                    f"ExpectedEffectSpec 8-tuples: {_exc}")
            _derived_full = derive_expected_effect_specs(
                command_kind, draft_fields["typed_payload"],
                business_effective_date=draft_fields[
                    "business_effective_date"],
                calendar_prev=self._calendar_prev_for(
                    command_kind, draft_fields),
                derivation_context=self._derivation_context(
                    draft_fields))
            if _carried_full != _derived_full:
                raise CmdContractError(
                    "expected_effect_specs do not equal the SS2.11.1 "
                    f"ExpectedEffectSpec derivation for {command_kind}: "
                    f"carried {_carried_full} != derived "
                    f"{_derived_full}; less-or-more or body-divergent "
                    "spec sets are BLOCKED, never rewritten")
        # Round-2 item 12: the draft's environment_binding must equal
        # the service binding exactly (all fields, digest included);
        # round 1 never compared them.
        if draft_fields["environment_binding"] != self._binding:
            raise CmdContractError(
                "draft environment_binding does not exactly equal the "
                "service environment binding (SS3.1 / SS9.2.1)")
        # SS3.1.1: draft_digest IS the 27-key command_digest.
        command_digest = digest_of(
            "CMD-COMMAND-DIGEST-v1",
            {k: draft_fields[k] for k in included})
        # Round-2 item 11: a caller-supplied draft_digest that differs
        # from the computed command_digest is rejected; round 1
        # silently overwrote it.
        if draft_fields["draft_digest"] != command_digest:
            raise CmdContractError(
                "draft_digest does not equal the computed "
                "CMD-COMMAND-DIGEST-v1 command_digest (SS3.1.1); "
                "mismatched caller digests are rejected, not overwritten")
        row = {
            "command_id": draft_fields["command_id"],
            "command_group_id": draft_fields["command_group_id"],
            "command_kind": command_kind,
            "target_domain": draft_fields["target_domain"].value
            if hasattr(draft_fields["target_domain"], "value")
            else draft_fields["target_domain"],
            "target_identity_key": draft_fields["target_identity_key"],
            "queue_version_id": draft_fields["queue_version_id"],
            "proposal_ref": draft_fields["proposal_ref"],
            "proposal_version": draft_fields["proposal_version"],
            "proposal_digest": draft_fields["proposal_digest"],
            "environment_binding_digest": self._binding.binding_digest,
            "submission_idempotency_key":
                draft_fields["submission_idempotency_key"],
            "submitter_principal_id": draft_fields["submitter_principal_id"],
            "submitter_principal_kind": draft_fields["submitter_principal_kind"],
            "submitter_verified_identity_ref":
                draft_fields["submitter_verified_identity_ref"],
            "payload": _to_jsonable(draft_fields),
            "command_digest": command_digest,
            "draft_digest": command_digest,
            "created_at": _now(),
        }
        # Round-3 S1: the SS3.5 resolved-kind mismatch at this entry
        # is a source-class refusal and must leave an
        # ADMISSION_REJECTION audit row.  The in-transaction check
        # below cannot carry the audit (it would roll back with the
        # transaction), so the mismatch is detected on the immutable
        # registration row BEFORE the transaction opens and the audit
        # is written first; the in-lock check stays as backstop.
        _pre_proposal = self._proposal_for(draft_fields["proposal_ref"])
        if _pre_proposal["resolved_command_kind"] != command_kind:
            self._source_refusal_audit(
                principal=builder,
                detail_ref="SS3.5:register_draft:resolved-kind-mismatch")
            raise CmdContractError(
                f"SS3.5 resolves this proposal to "
                f"{_pre_proposal['resolved_command_kind']}, not "
                f"{command_kind}")
        # Round-2 items 13/21: all state checks and the insert run
        # inside one transaction under the environment single lock; a
        # concurrent same-key insert resolves to replay-or-reject
        # after rollback instead of surfacing as a raw store error.
        try:
            with self._store.transaction():
                self._store.acquire_environment_lock(
                    environment_lock_key(self._binding.binding_digest))
                qv = self._store.fetch_one(
                    "queue_version_registration",
                    {"queue_version_id": draft_fields["queue_version_id"]})
                if qv is None:
                    raise CmdContractError(
                        f"unknown queue version "
                        f"{draft_fields['queue_version_id']}")
                if qv["proposal_ref"] != draft_fields["proposal_ref"] or \
                        qv["proposal_version"] != \
                        draft_fields["proposal_version"] or \
                        qv["proposal_digest"] != \
                        draft_fields["proposal_digest"]:
                    raise CmdContractError(
                        "draft (proposal_ref, proposal_version, "
                        "proposal_digest) does not exactly match its "
                        "queue version (SS3.1)")
                proposal = self._proposal_for(draft_fields["proposal_ref"])
                if proposal["resolved_command_kind"] != command_kind:
                    raise CmdContractError(
                        f"SS3.5 resolves this proposal to "
                        f"{proposal['resolved_command_kind']}, not "
                        f"{command_kind}")
                # SS5.4 mechanical affected-domain check: the draft
                # may not shrink the frozen row.
                row54 = self._section54_for_draft(draft_fields)
                if _domain_value(draft_fields["target_domain"]) != \
                        row54.target_domain:
                    raise CmdContractError(
                        f"SS5.4 fixes target_domain={row54.target_domain} "
                        f"for {command_kind}")
                draft_affected = {_domain_value(d)
                                  for d in draft_fields["affected_domains"]}
                if draft_affected != set(row54.affected_domains):
                    raise CmdContractError(
                        f"draft affected_domains {sorted(draft_affected)} "
                        f"!= SS5.4 derived {sorted(row54.affected_domains)}; "
                        "drafts may not shrink the frozen row (SS5.4)")
                state, _ = self.derive_queue_state(qv["queue_version_id"])
                self._check_draft_form(
                    draft_fields, proposal=proposal, state=state,
                    queue_version_id=qv["queue_version_id"])
                existing = self._store.fetch_one(
                    "command_draft",
                    {"submitter_principal_id":
                     draft_fields["submitter_principal_id"],
                     "submission_idempotency_key":
                         draft_fields["submission_idempotency_key"]},
                )
                if existing is not None:
                    if existing["command_digest"] != command_digest:
                        raise CmdContractError(
                            "submission idempotency key reused with a "
                            "different command digest (SS3.1 / SS3.13)")
                    return existing
                self._store.insert_row("command_draft", row)
                return row
        except CmdUniqueViolation:
            existing = self._store.fetch_one(
                "command_draft",
                {"submitter_principal_id":
                 draft_fields["submitter_principal_id"],
                 "submission_idempotency_key":
                     draft_fields["submission_idempotency_key"]},
            )
            if existing is not None and \
                    existing["command_digest"] == command_digest:
                return existing
            raise CmdContractError(
                "submission idempotency key reused with a different "
                "command digest (SS3.1 / SS3.13)")

    def _section54_for_draft(self, draft_fields: dict):
        command_kind = draft_fields["command_kind"]
        affected = {_domain_value(d)
                    for d in draft_fields["affected_domains"]}
        if command_kind == "EXIT_LIVE":
            return derive_section54_row(
                command_kind,
                exit_live_non_fade_with_active_pool=(
                    "ACTIVE_POOL_T_MINUS_1" in affected))
        if command_kind == "EXIT_POOL_QUALIFICATION":
            base = derive_section54_row(command_kind)
            if set(base.affected_domains) == affected:
                return base
            return derive_section54_row(
                command_kind, exit_pool_fade_reason=True)
        return derive_section54_row(command_kind)

    def _check_draft_form(self, draft_fields: dict, *, proposal: dict,
                          state: str, queue_version_id: str) -> None:
        """SS3.1 three draft forms; anything else fails closed."""
        command_kind = draft_fields["command_kind"]
        review_ref = draft_fields["review_ref"]
        # Round-4 group 3: BOTH matrices are validated for ALL THREE
        # forms before any form dispatch -- each must be a tuple/list
        # of length >= 1 and every entry must pass
        # validate_review_matrix_entry.  Round 3 validated entries
        # only inside the probe form, so an ordinary reviewed draft
        # or a pool direct-ruling draft could register with empty or
        # malformed matrices and approve() then copied them into the
        # approval record unchecked.  The probe form's fixed-shape
        # checks below are layered on top of this common gate.
        for matrix_name in ("review_matrix", "readback_matrix"):
            matrix = draft_fields[matrix_name]
            if isinstance(matrix, str) or \
                    not isinstance(matrix, (tuple, list)):
                raise CmdContractError(
                    f"draft {matrix_name} must be a tuple/list of "
                    "ReviewMatrixEntry (SS3.1.2, round-4 group 3)")
            if len(matrix) < 1:
                raise CmdContractError(
                    f"draft {matrix_name} must carry at least one "
                    "ReviewMatrixEntry (SS3.1.2, round-4 group 3)")
            for entry in matrix:
                validate_review_matrix_entry(entry)
        if command_kind in _PROBE_KINDS:
            # Form 3: permanently blocked probe draft (SS3.1 fractal 3).
            if state != "PENDING_REVIEW":
                raise CmdContractError(
                    "probe draft requires queue state PENDING_REVIEW "
                    f"(SS3.1), got {state}")
            if proposal["proposal_source_kind"] != "MANUAL":
                raise CmdContractError(
                    "probe drafts require a MANUAL_PROPOSAL source (SS3.1)")
            if review_ref is not None:
                raise CmdContractError(
                    "probe draft review_ref must be None (SS3.1)")
            if tuple(draft_fields["companion_expectations"]) != () or \
                    tuple(draft_fields["expected_effect_specs"]) != () or \
                    tuple(draft_fields["expected_effect_keys"]) != ():
                raise CmdContractError(
                    "probe draft companion_expectations / "
                    "expected_effect_specs / expected_effect_keys must "
                    "all be () (SS3.1 / SS5.4)")
            target_value = _domain_value(draft_fields["target_domain"])
            for matrix_name in ("review_matrix", "readback_matrix"):
                matrix = tuple(draft_fields[matrix_name])
                if len(matrix) != 1:
                    raise CmdContractError(
                        f"probe draft {matrix_name} must carry exactly "
                        "one BLOCKED probe entry (SS3.1)")
                # Round-2 item 4: the entry is validated against the
                # full SS3.1.2 typed shape (4-tuple, typed context,
                # typed semantics); round 1 accepted free 2-tuples.
                entry = validate_review_matrix_entry(matrix[0])
                if entry[0] != target_value:
                    raise CmdContractError(
                        f"probe draft {matrix_name} entry domain must "
                        "be the command target domain (SS3.1.2)")
                semantics = entry[3]
                if semantics[0] != "BLOCKED" or \
                        semantics[1] != "UNKNOWN" or \
                        tuple(semantics[2]) or \
                        tuple(semantics[3]) or tuple(semantics[4]) or \
                        semantics[5] is not None:
                    raise CmdContractError(
                        f"probe draft {matrix_name} entry must be the "
                        "fixed probe shape: expected_read_status="
                        "BLOCKED, expected_coverage_enumeration="
                        "UNKNOWN, all three object key sets empty, "
                        "expected_is_verified_legal_empty None "
                        "(SS3.1.2)")
                # Round-3 item 4: the round-2 shape check never read
                # semantics[1], so a probe entry claiming enumeration
                # VERIFIED could be persisted; and the readback
                # context was only shape-validated, not pinned to the
                # fixed command-path form.  The probe context is now
                # pinned field by field: produced-in-transaction, no
                # carried version, applied-local / manifest trade
                # date, no explicit date, EQ_LEDGER_AS_OF cutoff and
                # all three filters None (the domain and its fixed
                # as-of basis are already enforced by
                # validate_review_matrix_entry).
                context = entry[2]
                if context[1] != "PRODUCED_IN_TRANSACTION" or \
                        context[2] is not None or \
                        context[3] not in ("APPLIED_LOCAL_DATE",
                                           "MANIFEST_TRADE_DATE") or \
                        context[4] is not None or \
                        context[6] != "EQ_LEDGER_AS_OF" or \
                        context[7] is not None or \
                        context[8] is not None or \
                        context[9] is not None:
                    raise CmdContractError(
                        f"probe draft {matrix_name} entry context must "
                        "be the fixed command-path readback context: "
                        "PRODUCED_IN_TRANSACTION, carried version "
                        "None, APPLIED_LOCAL_DATE / MANIFEST_TRADE_DATE, "
                        "explicit date None, EQ_LEDGER_AS_OF cutoff, "
                        "all filters None (SS3.1.2)")
            return
        if review_ref is None:
            # Form 2: pool major direct-ruling exception (SS3.1 fractal 2).
            if command_kind not in _POOL_KINDS:
                raise CmdContractError(
                    "a draft without review_ref is only legal for the "
                    "pool direct-ruling exception (SS3.1)")
            if state != "PENDING_REVIEW":
                raise CmdContractError(
                    "pool direct-ruling draft requires queue state "
                    f"PENDING_REVIEW (SS3.1), got {state}")
            if proposal["producer_module"] != "M11":
                raise CmdContractError(
                    "pool direct-ruling draft requires the fixed M11 "
                    "proposal (SS3.1)")
            return
        # Form 1: regular reviewed path.
        if state != "REVIEW_CONFIRMED":
            raise CmdContractError(
                f"regular draft requires queue state REVIEW_CONFIRMED "
                f"(SS3.1), got {state}")
        bound = self._bound_review_ref(queue_version_id)
        if bound is None or review_ref != bound:
            raise CmdContractError(
                "draft review_ref must exactly equal the queue version's "
                "unique bound ANALYST_CONFIRMED review_id (SS3.6)")

    # -- stage 3b: approval (SS3.3 / SS3.9 / SS10.7.1) ------------------------

    def approve(self, *, command_id: str, owner: dict, decision: str,
                approval_purpose_kind: str = "NORMAL_COMMAND_EXECUTION",
                review_mode: str | None = None,
                direct_ruling_basis_refs: tuple = (),
                direct_ruling_declaration: str | None = None,
                reason_ref: str | None = None) -> dict:
        owner = self._verify(owner, "OWNER_APPROVER")
        _closed(decision, APPROVAL_DECISIONS, "approval_decision")
        _closed(approval_purpose_kind, APPROVAL_PURPOSE_KINDS,
                "approval_purpose_kind")
        if review_mode is not None:
            _closed(review_mode, REVIEW_MODES, "review_mode")
        # Round-6 group 6/8: direct_ruling_basis_refs is strictly
        # normalised at the approve ENTRY, for both review modes --
        # round 5 normalised only on the OWNER_DIRECT_RULING branch,
        # so the ANALYST_REVIEWED path stored tuple()/list() output
        # unchecked (a bare string split into characters, an int
        # element escaping as a bare TypeError in digest_of).
        direct_ruling_basis_refs = _strict_refs(
            direct_ruling_basis_refs, "direct_ruling_basis_refs")
        draft = self._store.fetch_one("command_draft",
                                      {"command_id": command_id})
        if draft is None:
            raise CmdContractError(f"unknown draft {command_id}")
        command_kind = draft["command_kind"]
        if command_kind in PERMANENTLY_BLOCKED_KINDS:
            # Round-2 item 5: the refusal covers the FULL permanently
            # blocked set.  Round 1 refused only the two probe kinds
            # here, leaving CHANGE_SCOPE to be caught by accident of
            # the missing draft path; the depth check now names all
            # three kinds at this entry too.
            raise CmdContractError(
                f"{command_kind} approval entry (APPROVED and "
                "NOT_APPROVED alike) is permanently BLOCKED (SS3.5 / "
                "SS5.4 / SS10.7.1); no OwnerApprovalRecord is written "
                "and no approval is burned")
        # Round-2 item 8: SS3.3 approval_purpose_kind discriminator.
        # The RESERVED purpose blocks the ordinary entry outright; a
        # correction command requires CORRECTION_REGISTRATION_ERROR
        # (and its registration_error_proof, unimplemented in this
        # slice, so correction approvals fail closed); every other
        # command requires NORMAL_COMMAND_EXECUTION.
        if approval_purpose_kind == \
                "EXPLICIT_NEW_BUSINESS_RULING_RESERVED":
            raise CmdContractError(
                "approval_purpose_kind="
                "EXPLICIT_NEW_BUSINESS_RULING_RESERVED: the ordinary "
                "approval entry is BLOCKED until the reserved ruling "
                "exists (SS3.3)")
        if command_kind == "CORRECT_FORMAL_HISTORY":
            if approval_purpose_kind != "CORRECTION_REGISTRATION_ERROR":
                raise CmdContractError(
                    "CORRECT_FORMAL_HISTORY approval requires "
                    "approval_purpose_kind="
                    "CORRECTION_REGISTRATION_ERROR (SS3.3)")
            raise CmdContractError(
                "registration_error_proof is not implemented in "
                "slice 1; CORRECT_FORMAL_HISTORY approval fails closed "
                "until the proof object lands (SS3.3)")
        if approval_purpose_kind != "NORMAL_COMMAND_EXECUTION":
            raise CmdContractError(
                "non-correction commands require approval_purpose_kind="
                "NORMAL_COMMAND_EXECUTION (SS3.3)")
        if draft["command_group_id"] is not None:
            raise CmdContractError(
                "group commands cannot be approved from a single member "
                "draft in slice 1 (SS3.2 / SS3.8); fail-closed")
        if command_kind in _GATED_KINDS and decision == "APPROVED" and \
                not SLICE2_ROOT_GRID_LANDED:
            raise CmdContractError(
                f"{command_kind} approval is hard-gated: "
                f"{ESTABLISH_RESTART_GATE} (issue #15 ruling, self-report "
                "item 2)")
        existing = self._store.fetch_one(
            "owner_approval_record",
            {"environment_binding_digest": self._binding.binding_digest,
             "command_id": command_id})
        if existing is not None:
            withdrawn = self._store.fetch_rows(
                "owner_decision_event",
                {"approval_ref": existing["approval_id"],
                 "decision_kind": "WITHDRAW_BEFORE_EXECUTION"})
            if withdrawn:
                raise CmdContractError(
                    "approval already withdrawn; WITHDRAWN is terminal "
                    "(SS3.10)")
            if existing["approval_decision"] == decision:
                return existing
            raise CmdContractError(
                "an approval record already exists for this command "
                "(SS3.3: one approval record per (environment, "
                "command_id))")
        payload = draft["payload"]
        inferred_mode = "ANALYST_REVIEWED" if payload["review_ref"] \
            else "OWNER_DIRECT_RULING"
        if review_mode is not None and review_mode != inferred_mode:
            raise CmdContractError(
                f"review_mode={review_mode} contradicts the draft form "
                f"({inferred_mode}); review_mode is declared on the "
                "approval record only (SS3.3)")
        review_mode = inferred_mode
        proposal = self._proposal_for(draft["proposal_ref"])
        if owner["principal_id"] == proposal["producer_principal_id"]:
            raise CmdContractError(
                "owner and proposer must be different physical subjects "
                "(SS3.5.1)")
        state, _ = self.derive_queue_state(draft["queue_version_id"])
        review = None
        if review_mode == "ANALYST_REVIEWED":
            if state != "REVIEW_CONFIRMED":
                raise CmdContractError(
                    f"ANALYST_REVIEWED approval requires queue state "
                    f"REVIEW_CONFIRMED, got {state} (SS3.9 / SS10.7.1)")
            bound = self._bound_review_ref(draft["queue_version_id"])
            if bound is None or payload["review_ref"] != bound:
                raise CmdContractError(
                    "draft review_ref must exactly equal the unique "
                    "bound review_id (SS3.6)")
            review = self._store.fetch_one(
                "analyst_review_record", {"review_id": bound})
            if review is None or review["review_decision"] != "CONFIRMED":
                raise CmdContractError("no effective CONFIRMED review")
            if owner["principal_id"] == review["reviewer_principal_id"]:
                raise CmdContractError(
                    "owner and reviewer must be different physical "
                    "subjects (SS3.5.1)")
            event_kind = "OWNER_APPROVED" if decision == "APPROVED" \
                else "OWNER_NOT_APPROVED"
        else:
            if command_kind not in _POOL_KINDS:
                raise CmdContractError(
                    "OWNER_DIRECT_RULING is only legal for pool commands "
                    "(SS3.7 / SS10.7.1)")
            if state != "PENDING_REVIEW":
                raise CmdContractError(
                    f"OWNER_DIRECT_RULING requires queue state "
                    f"PENDING_REVIEW, got {state} (SS10.7.1)")
            if payload["review_ref"] is not None:
                raise CmdContractError(
                    "direct-ruling draft must carry review_ref=None")
            review_events = self._store.fetch_rows(
                "queue_version_event",
                {"queue_version_id": draft["queue_version_id"]})
            if any(e["event_kind"] in ("ANALYST_CONFIRMED",
                                       "ANALYST_REJECTED")
                   for e in review_events):
                raise CmdContractError(
                    "direct-ruling version must have no bound review "
                    "event (SS10.7.1)")
            if not direct_ruling_basis_refs or \
                    not direct_ruling_declaration:
                raise CmdContractError(
                    "direct ruling requires direct_ruling_basis_refs "
                    "and a direct_ruling_declaration (SS3.3)")
            # Round-5 group 8 normalised the refs on this branch
            # only; round-6 group 6/8 moved the strict
            # normalisation to the approve entry (both modes).
            event_kind = "OWNER_APPROVED_DIRECT" if decision == "APPROVED" \
                else "OWNER_NOT_APPROVED"
        from datetime import date as _date
        bed = payload["business_effective_date"]
        fields = {
            "approval_decision": decision,
            "approval_id": _uid("appr"),
            "approval_purpose_kind": approval_purpose_kind,
            "approved_at": _now(),
            "approved_command_item_id": command_id,
            "business_effective_date":
                _date.fromisoformat(bed) if isinstance(bed, str) else bed,
            "command_digest": draft["command_digest"],
            "command_group_id": draft["command_group_id"],
            "command_id": command_id,
            "companion_expectations": _retuple(payload["companion_expectations"]),
            "direct_ruling_basis_refs": tuple(direct_ruling_basis_refs),
            "direct_ruling_declaration": direct_ruling_declaration,
            "environment_binding": self._binding,
            "expected_parent_versions": _retuple(payload["expected_parent_versions"]),
            "group_digest": None,
            "member_command_ids": (),
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "readback_matrix": _retuple(payload["readback_matrix"]),
            "review_digest": review["review_digest"] if review else None,
            "review_matrix": _retuple(payload["review_matrix"]),
            "review_mode": review_mode,
            "review_ref": review["review_id"] if review else None,
            "reviewer_principal_id":
                review["reviewer_principal_id"] if review else None,
            "reviewer_principal_kind":
                review["reviewer_principal_kind"] if review else None,
        }
        digest = digest_of("OwnerApprovalRecord", fields)
        row = {
            "approval_id": fields["approval_id"],
            "command_id": command_id,
            "command_group_id": draft["command_group_id"],
            "approval_decision": decision,
            "approval_purpose_kind": approval_purpose_kind,
            "command_digest": draft["command_digest"],
            # S2: approved_command_item_id is a persisted column read
            # back by the execution key derivation, not a value carried
            # only inside the digest fields.
            "approved_command_item_id": command_id,
            "review_ref": fields["review_ref"],
            "review_digest": fields["review_digest"],
            "review_mode": review_mode,
            "direct_ruling_basis_refs": list(direct_ruling_basis_refs),
            "direct_ruling_declaration": direct_ruling_declaration,
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "environment_binding_digest": self._binding.binding_digest,
            "approved_at": fields["approved_at"],
            "approval_digest": digest,
        }
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        # Round-2 item 21: the write transaction takes the SS5.5
        # environment single lock and re-checks the decisive state
        # (no racing approval; queue state unchanged) inside the lock
        # before writing.  Round 1 checked state lock-free and wrote
        # under a bare transaction.
        with self._store.transaction():
            self._store.acquire_environment_lock(
                environment_lock_key(self._binding.binding_digest))
            raced = self._store.fetch_one(
                "owner_approval_record",
                {"environment_binding_digest": self._binding.binding_digest,
                 "command_id": command_id})
            if raced is not None:
                # Round-4 group 6: before a raced approval is
                # replayed to the caller, the withdrawal state and
                # the queue state are re-checked inside the lock;
                # round 3 returned the raced row bare, so an approval
                # withdrawn in the race window (or whose queue version
                # had moved on) was handed back as if live.
                raced_withdrawn = self._store.fetch_rows(
                    "owner_decision_event",
                    {"approval_ref": raced["approval_id"],
                     "decision_kind": "WITHDRAW_BEFORE_EXECUTION"})
                if raced_withdrawn:
                    raise CmdContractError(
                        "the raced approval was already withdrawn; "
                        "WITHDRAWN is terminal and the raced row is "
                        "not replayed (SS3.10, round-4 group 6)")
                raced_state, _ = self.derive_queue_state(
                    draft["queue_version_id"])
                if raced_state == "WITHDRAWN":
                    raise CmdContractError(
                        "the queue version is WITHDRAWN under the "
                        "environment lock; the raced approval is not "
                        "replayed (SS3.10, round-4 group 6)")
                if raced["approval_decision"] == decision:
                    return raced
                raise CmdContractError(
                    "an approval record appeared under the environment "
                    "lock (SS3.3: one approval record per (environment, "
                    "command_id))")
            locked_state, _ = self.derive_queue_state(
                draft["queue_version_id"])
            if locked_state != state:
                raise CmdContractError(
                    f"queue state changed under the environment lock: "
                    f"{state} -> {locked_state}; approval refused "
                    "(SS3.9 / SS5.5)")
            if command_kind in _GATED_KINDS and decision == "APPROVED":
                # SS10.4 C5.5 (slice-2 fix round item 1): the
                # approval entry is the serialised authority under
                # the environment single lock.  The UB-17 leg (Live
                # overlap / approved-unexecuted overlap) and the
                # baseline-missing UNKNOWN leg are refused HERE --
                # the draft stays DRAFT, the queue version stays
                # REVIEW_CONFIRMED, no approval is burned.  UB-18
                # and same-set cells remain deterministic
                # execute-side BLOCKED verdicts (their enqueue /
                # planner handling is unchanged).
                from core.contracts.cmd import _payload_mapping
                from engines.cmd_engine.write_set import (
                    _root_id_tuple, evaluate_root_grid)
                _typed = _payload_mapping(
                    payload.get("typed_payload") or ())
                # Fix round 12 item 1 (the fifth leg): the queue
                # Root set is read by the one Root-set reader,
                # exactly as the approved-pending leg since
                # round 11.  The old truthiness chain normalised
                # a tampered [] to () -- and a bare string into
                # one-letter roots -- so the grid classified NEW
                # and the approval-entry HELD_UB17 /
                # UNKNOWN_BLOCKED refusal was silently erased
                # while the approval burned.  A gated draft
                # legally declares a non-empty Root set, so a
                # draft declaring NO Root field at all fails
                # closed here too.
                _roots = _typed.get("root_identity_refs")
                if _roots is None:
                    _roots = _typed.get("restart_root_ids")
                _verdict = evaluate_root_grid(
                    self._store, self._binding.binding_digest,
                    root_refs=_root_id_tuple(
                        _roots,
                        "the approval-entry queue Root set"),
                    exclude_command_id=command_id,
                    exclude_group_id=draft["command_group_id"])
                if _verdict["status"] in (
                        "HELD_UB17", "UNKNOWN_BLOCKED"):
                    raise CmdContractError(
                        f"SS10.4 approval-entry Root guard refuses "
                        f"{command_kind}: {_verdict['status']} "
                        f"({_verdict['diagnostic']}); approval "
                        "refused under the environment lock, draft "
                        "not burned")
            self._store.insert_row("owner_approval_record", row)
            self._queue_event(
                queue_version_id=draft["queue_version_id"],
                theme_id=qv["theme_id"], event_kind=event_kind,
                actor=owner, linked_record_kind="OWNER_APPROVAL",
                linked_record_ref=row["approval_id"])
        return row

    def _decision_event(self, *, approval_ref: str, command_id: str,
                        command_digest: str, decision_kind: str,
                        owner: dict, reason_ref: str | None) -> dict:
        _closed(decision_kind, DECISION_KINDS, "decision_kind")
        fields = {
            "approval_ref": approval_ref,
            "command_digest": command_digest,
            "command_id": command_id,
            "decided_at": _now(),
            "decision_event_id": _uid("dec"),
            "decision_kind": decision_kind,
            "environment_binding": self._binding,
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "reason_ref": reason_ref,
        }
        digest = digest_of("OwnerDecisionEvent", fields)
        row = {
            "decision_event_id": fields["decision_event_id"],
            "approval_ref": approval_ref,
            "command_id": command_id,
            "command_digest": command_digest,
            "decision_kind": decision_kind,
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "environment_binding_digest": self._binding.binding_digest,
            "reason_ref": reason_ref,
            "decided_at": fields["decided_at"],
            "decision_digest": digest,
        }
        self._store.insert_row("owner_decision_event", row)
        return row

    def _check_withdrawal_events(self, events, *, command_id: str) -> None:
        """Round-6 group 6: every withdrawal decision event read
        under an approval must name THIS command and THIS
        environment.  SS3.13 step 2 identity-checks all decision
        events of the approval, so this is the backstop for the
        step-3 closure paths that consume the withdrawal set."""
        for event in events:
            if event["command_id"] != command_id or \
                    event["environment_binding_digest"] != \
                    self._binding.binding_digest:
                raise CmdContractError(
                    "a WITHDRAW_BEFORE_EXECUTION decision event "
                    "under this approval names a different command "
                    "or environment; consistency violation, "
                    "fail-closed (SS3.10 / SS3.13 step 3, round-6 "
                    "group 6)")

    def withdraw_approval(self, *, command_id: str, owner: dict,
                          reason_ref: str | None = None) -> dict:
        """SS3.10 withdrawal: environment lock first, mechanical proof
        inside the lock, then decision event + WITHDRAWN queue event in
        the same transaction."""
        owner = self._verify(owner, "OWNER_APPROVER")
        draft = self._store.fetch_one("command_draft",
                                      {"command_id": command_id})
        if draft is None:
            raise CmdContractError(f"unknown draft {command_id}")
        approval = self._store.fetch_one(
            "owner_approval_record",
            {"environment_binding_digest": self._binding.binding_digest,
             "command_id": command_id,
             "approval_decision": "APPROVED"})
        if approval is None:
            raise CmdContractError("no APPROVED approval to withdraw")
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        with self._store.transaction():
            self._store.acquire_environment_lock(
                environment_lock_key(self._binding.binding_digest))
            state, _ = self.derive_queue_state(draft["queue_version_id"])
            if state != "OWNER_APPROVED":
                raise CmdContractError(
                    f"withdrawal requires persistent state OWNER_APPROVED, "
                    f"got queue state {state} (SS3.10)")
            attempts = self._store.fetch_rows(
                "command_attempt", {"command_id": command_id})
            for attempt in attempts:
                # Round-2 item 16: derive from ALL result events of
                # the attempt; round 1 fetch_one raised on multi-row
                # attempts and misread the state.
                derived, _, _ = self._derive_attempt(attempt["attempt_id"])
                if derived in ("APPLYING", "COMMIT_UNKNOWN"):
                    raise CmdContractError(
                        "unclosed COMMIT_UNKNOWN / APPLYING attempt "
                        "residue; withdrawal is forbidden until SS7.11 "
                        "reconciliation closes it (SS3.10)")
            if self._store.fetch_one(
                    "applied_command_receipt", {"command_id": command_id}):
                raise CmdContractError(
                    "an applied receipt exists; the command is APPLIED "
                    "and cannot be withdrawn (SS3.10)")
            if self._store.fetch_one(
                    "command_ledger", {"command_id": command_id}):
                raise CmdContractError(
                    "a committed CommandLedger row exists; the command "
                    "cannot be withdrawn (SS3.10)")
            event = self._decision_event(
                approval_ref=approval["approval_id"], command_id=command_id,
                command_digest=draft["command_digest"],
                decision_kind="WITHDRAW_BEFORE_EXECUTION", owner=owner,
                reason_ref=reason_ref)
            self._queue_event(
                queue_version_id=draft["queue_version_id"],
                theme_id=qv["theme_id"], event_kind="WITHDRAWN",
                actor=owner, linked_record_kind="OWNER_DECISION_EVENT",
                linked_record_ref=event["decision_event_id"])
        return event

    # -- stage 4: execution entry (SS3.13 / SS4.5 / SS7.3) --------------------

    def _attempt_executor_row(self, attempt: dict) -> dict:
        """Rebuild and re-verify the ORIGINAL executor identity row
        of an attempt (round-3 item 15).  Result events for an attempt
        are recorded by its own executor (SS3.4); an idempotent replay
        by a different caller must not substitute the caller, so the
        recorded-by identity is taken from the attempt row itself and
        verified against the registry (a revoked or mismatched
        original executor fails closed)."""
        row = self._verify_identity_row(
            principal_id=attempt["executor_principal_id"],
            principal_kind=attempt["executor_principal_kind"],
            environment_scope=self._binding.binding_digest)
        if row["identity_registration_id"] != \
                attempt["executor_verified_identity_ref"]:
            raise CmdContractError(
                "attempt executor identity does not match the "
                "registered identity; residue closure refused (SS3.4)")
        return row

    def _derive_attempt(self, attempt_id: str):
        """Derive one attempt's state from ALL its result events
        (round-2 item 16).

        Returns (derived_status, terminal_row_or_None, all_rows):
        any terminal result (SUCCEEDED / BLOCKED / FAILED) closes the
        attempt; otherwise an unclosed COMMIT_UNKNOWN event outranks
        the bare APPLYING residue.  Round 1 read a single row with
        fetch_one and raised on multi-event attempts.
        """
        rows = self._store.fetch_rows(
            "command_attempt_result_event", {"attempt_id": attempt_id})
        # Round-4 group 6: terminal selection is deterministic --
        # result rows are ordered by (finished_at,
        # attempt_result_event_id) before the terminal row is
        # picked, and two DIFFERENT terminal statuses on one attempt
        # are a consistency violation, never a fetch-order accident.
        # Round 3 took terminal[-1] of an unordered fetch.
        rows = sorted(
            rows, key=lambda r: (r["finished_at"],
                                 r["attempt_result_event_id"]))
        terminal = [r for r in rows
                    if r["result_status"] in ATTEMPT_TERMINAL_STATUSES]
        if terminal:
            statuses = {r["result_status"] for r in terminal}
            if len(statuses) > 1:
                raise CmdContractError(
                    "attempt carries multiple different terminal "
                    f"result statuses {sorted(statuses)}; consistency "
                    "violation, fail-closed (SS3.4, round-4 group 6)")
            return terminal[-1]["result_status"], terminal[-1], rows
        if any(r["result_status"] == "COMMIT_UNKNOWN" for r in rows):
            return "COMMIT_UNKNOWN", None, rows
        return "APPLYING", None, rows

    def _failed_audit(self, *, command_id: str | None, attempt_id: str | None,
                      attempt_kind: str, failure_class: str,
                      failure_code: str, failure_outcome: str,
                      failure_detail_ref: str, principal: dict,
                      rollback_confirmed: bool) -> dict:
        _closed(attempt_kind, AUDIT_ATTEMPT_KINDS, "attempt_kind")
        _closed(failure_class, FAILURE_CLASSES, "failure_class")
        _closed(failure_outcome, FAILURE_OUTCOMES, "failure_outcome")
        fields = {
            "attempt_id": attempt_id,
            "attempt_kind": attempt_kind,
            "command_id": command_id,
            "environment_binding": self._binding,
            "failed_audit_id": _uid("faudit"),
            "failure_class": failure_class,
            "failure_code": failure_code,
            "failure_detail_ref": failure_detail_ref,
            "failure_outcome": failure_outcome,
            "observed_at": _now(),
            "principal_id": principal["principal_id"],
            "principal_kind": principal["principal_kind"],
            "principal_verified_identity_ref":
                principal["identity_registration_id"],
            "production_manifest_ref": None,
            "request_ref": None,
            "rollback_confirmed": rollback_confirmed,
        }
        digest = digest_of("FailedAttemptAuditRecord", fields)
        row = {
            "failed_audit_id": fields["failed_audit_id"],
            "attempt_id": attempt_id,
            "command_id": command_id,
            "attempt_kind": attempt_kind,
            "failure_class": failure_class,
            "failure_code": failure_code,
            "failure_outcome": failure_outcome,
            "failure_detail_ref": failure_detail_ref,
            "request_ref": None,
            "production_manifest_ref": None,
            "rollback_confirmed": rollback_confirmed,
            "principal_id": principal["principal_id"],
            "principal_kind": principal["principal_kind"],
            "principal_verified_identity_ref":
                principal["identity_registration_id"],
            "environment_binding_digest": self._binding.binding_digest,
            "observed_at": fields["observed_at"],
            "audit_digest": digest,
        }
        self._store.insert_row("failed_attempt_audit_record", row)
        return row

    def _check_identity_registration(self, *, identity_ref,
                                     principal_id, principal_kind,
                                     expected_kind=None):
        """Round-6 supplement item 2 (comment 7839640833): resolve
        an identity ref to its registration row and compare the
        principal it names.  Returns a mismatch reason or None.
        A revoked registration does not verify.

        Round-7 item 3 (comment 7840228757): the check is PINNED.
        The registration row must carry THIS environment's scope
        (environment_scope == the service binding_digest) and, when
        the caller names an expected role for the slot, the row's
        principal_kind must BE that role -- rounds 1-6 compared
        only the principal the CONSUMED row claimed for itself, and
        a digest can be recomputed by anyone (it carries no key),
        so scope and role are the substantive checks."""
        reg = self._store.fetch_one(
            "trusted_identity_registration",
            {"identity_registration_id": identity_ref})
        if reg is None:
            return "identity-registration-missing"
        if reg["environment_scope"] != self._binding.binding_digest:
            return "identity-registration-scope-mismatch"
        if reg["principal_id"] != principal_id or \
                reg["principal_kind"] != principal_kind:
            return "identity-registration-mismatch"
        if expected_kind is not None and \
                (principal_kind != expected_kind or
                 reg["principal_kind"] != expected_kind):
            return "identity-registration-role-mismatch"
        if self._store.fetch_one(
                "identity_revocation_event",
                {"identity_registration_id": identity_ref}) is not None:
            return "identity-registration-revoked"
        return None

    def _verify_terminal_attempt(self, attempt, terminal_row, *,
                                 auditor) -> None:
        """Round-6 supplement item 2: before a terminal attempt is
        replayed as a command's terminal state, its executor's
        registration row is resolved and BOTH digests (attempt and
        terminal result event) are recomputed.  Rounds 1-5
        identity-checked command_id / environment / digest of the
        COMMAND only, so a planted BLOCKED row with a forged
        executor and unrecomputed digests replayed as a genuine
        terminal.  A mismatch leaves a FOREIGN_OBJECT_REFUSAL audit
        and refuses the replay.

        Round-7 item 3 (comment 7840228757): the executor check is
        role-pinned to CMD_EXECUTOR with the environment scope
        pinned by _check_identity_registration, and the terminal
        row is additionally bound to the attempt, its recorded_by
        registration is resolved and role-pinned, and the SS3.4
        pairing is re-checked on the stored row.

        Round-9 item 2 (comment 7857898065): on the BLOCKED side
        the binding leg additionally pins the bound audit row's
        attempt_kind to COMMAND_ATTEMPT, requires its
        failure_outcome to equal the terminal's status, and
        recomputes its audit_digest over the frozen field set --
        rounds 1-8 bound the row on identity fields alone, and
        BLOCKED had no second evidence leg, so a fully bound row
        written for a non-attempt subject, finalised under the
        other outcome, or carrying a forged digest verified as a
        BLOCKED terminal's evidence.  (The FAILED side receives
        the same three checks in _verify_failed_evidence.)"""
        reason = self._check_identity_registration(
            identity_ref=attempt["executor_verified_identity_ref"],
            principal_id=attempt["executor_principal_id"],
            principal_kind=attempt["executor_principal_kind"],
            expected_kind="CMD_EXECUTOR")
        if reason is None:
            attempt_fields = {
                "attempt_id": attempt["attempt_id"],
                "attempt_started_at": attempt["attempt_started_at"],
                "command_digest": attempt["command_digest"],
                "command_group_id": attempt["command_group_id"],
                "command_id": attempt["command_id"],
                "environment_binding": self._binding,
                "execution_idempotency_key":
                    attempt["execution_idempotency_key"],
                "executor_principal_id":
                    attempt["executor_principal_id"],
                "executor_principal_kind":
                    attempt["executor_principal_kind"],
                "executor_verified_identity_ref":
                    attempt["executor_verified_identity_ref"],
                "group_attempt_id": attempt["group_attempt_id"],
            }
            if digest_of("CommandAttempt", attempt_fields) != \
                    attempt["attempt_digest"]:
                reason = "attempt-digest-mismatch"
        if reason is None and terminal_row is not None:
            # Round-7 item 3 (comment 7840228757): the terminal row
            # is BOUND to its attempt before its digest is believed
            # -- command, execution key, executor trio and group
            # fields must all name THIS attempt.  Rounds 1-6
            # recomputed the row's digest over its own fields, so a
            # self-consistent row planted against a different
            # attempt / command verified as this attempt's terminal.
            if terminal_row["attempt_id"] != attempt["attempt_id"] or \
                    terminal_row["command_id"] != \
                    attempt["command_id"] or \
                    terminal_row["execution_idempotency_key"] != \
                    attempt["execution_idempotency_key"] or \
                    terminal_row["executor_principal_id"] != \
                    attempt["executor_principal_id"] or \
                    terminal_row["executor_principal_kind"] != \
                    attempt["executor_principal_kind"] or \
                    terminal_row["executor_verified_identity_ref"] != \
                    attempt["executor_verified_identity_ref"] or \
                    terminal_row["command_group_id"] != \
                    attempt["command_group_id"] or \
                    terminal_row["group_attempt_id"] != \
                    attempt["group_attempt_id"]:
                reason = "result-event-attempt-binding-mismatch"
        if reason is None and terminal_row is not None:
            result_fields = {
                "attempt_id": terminal_row["attempt_id"],
                "attempt_result_event_id":
                    terminal_row["attempt_result_event_id"],
                "attempt_termination_kind":
                    terminal_row["attempt_termination_kind"],
                "command_group_id": terminal_row["command_group_id"],
                "command_id": terminal_row["command_id"],
                "execution_idempotency_key":
                    terminal_row["execution_idempotency_key"],
                "executor_principal_id":
                    terminal_row["executor_principal_id"],
                "executor_principal_kind":
                    terminal_row["executor_principal_kind"],
                "executor_verified_identity_ref":
                    terminal_row["executor_verified_identity_ref"],
                "failure_audit_ref": terminal_row["failure_audit_ref"],
                "finished_at": terminal_row["finished_at"],
                "group_attempt_id": terminal_row["group_attempt_id"],
                "receipt_ref": terminal_row["receipt_ref"],
                "recorded_by_principal_id":
                    terminal_row["recorded_by_principal_id"],
                "recorded_by_principal_kind":
                    terminal_row["recorded_by_principal_kind"],
                "recorded_by_verified_identity_ref":
                    terminal_row["recorded_by_verified_identity_ref"],
                "result_status": terminal_row["result_status"],
            }
            if digest_of("CommandAttemptResultEvent",
                         result_fields) != \
                    terminal_row["result_digest"]:
                reason = "result-digest-mismatch"
        if reason is None and terminal_row is not None:
            # Round-7 item 3: the recorded_by identity is resolved
            # and role-pinned (the attempt's own CMD_EXECUTOR for a
            # SUCCEEDED terminal, CMD_FAILURE_AUDITOR for FAILED /
            # BLOCKED), and the SS3.4 status / termination /
            # audit-ref / receipt pairing is re-checked on the
            # stored row -- rounds 1-6 enforced the pairing only at
            # the write entry, so a planted row violating it (a
            # SUCCEEDED terminal with no receipt, a BLOCKED
            # terminal recorded by the executor) verified and
            # replayed.
            _status = terminal_row["result_status"]
            _expected_recorder = "CMD_EXECUTOR" if \
                _status == "SUCCEEDED" else "CMD_FAILURE_AUDITOR"
            _rec_reason = self._check_identity_registration(
                identity_ref=terminal_row[
                    "recorded_by_verified_identity_ref"],
                principal_id=terminal_row["recorded_by_principal_id"],
                principal_kind=terminal_row[
                    "recorded_by_principal_kind"],
                expected_kind=_expected_recorder)
            if _rec_reason is not None:
                reason = f"result-event-recorded-by:{_rec_reason}"
            elif _status == "SUCCEEDED" and (
                    terminal_row["recorded_by_principal_id"] !=
                    attempt["executor_principal_id"] or
                    terminal_row["recorded_by_principal_kind"] !=
                    attempt["executor_principal_kind"] or
                    terminal_row[
                        "recorded_by_verified_identity_ref"] !=
                    attempt["executor_verified_identity_ref"]):
                # Round-8 item 5 (comment 7857299069): the
                # recorded_by binding is the executor's full trio
                # -- rounds 1-7 compared principal_id alone, so a
                # SUCCEEDED terminal recorded under the executor's
                # id but a different kind / identity ref verified.
                reason = "result-event-recorded-by-not-own-executor"
            else:
                _term = terminal_row["attempt_termination_kind"]
                _pairing_ok = True
                if _status == "SUCCEEDED":
                    _pairing_ok = (
                        _term == "NORMAL_COMPLETION"
                        and bool(terminal_row["receipt_ref"])
                        and terminal_row["failure_audit_ref"] is None)
                elif _status == "FAILED":
                    _pairing_ok = (
                        _term == "TECHNICAL_FAILURE"
                        and bool(terminal_row["failure_audit_ref"])
                        and terminal_row["receipt_ref"] is None)
                elif _status == "BLOCKED":
                    _pairing_ok = (
                        _term in ("DETERMINISTIC_REJECTION",
                                  "WITHDRAWN_BEFORE_COMMIT",
                                  "CONSISTENCY_VIOLATION")
                        and bool(terminal_row["failure_audit_ref"])
                        and terminal_row["receipt_ref"] is None)
                if not _pairing_ok:
                    reason = "result-event-pairing-mismatch"
                elif _status == "SUCCEEDED":
                    # Round-8 item 5: receipt_ref must resolve to a
                    # real receipt row bound to this command and
                    # execution key -- rounds 1-7 required only a
                    # non-empty string, so a SUCCEEDED terminal
                    # naming a ghost receipt verified.
                    _receipt = self._store.fetch_one(
                        "applied_command_receipt",
                        {"receipt_id": terminal_row["receipt_ref"]})
                    if _receipt is None or \
                            _receipt["command_id"] != \
                            attempt["command_id"] or \
                            _receipt[
                                "execution_idempotency_key"] != \
                            attempt["execution_idempotency_key"]:
                        reason = ("result-event-receipt-binding-"
                                  "mismatch")
                elif _status in ("FAILED", "BLOCKED"):
                    # Round-8 item 4: failure_audit_ref must resolve
                    # to a real evidence row for THIS attempt, and
                    # that row's principal trio must equal the
                    # terminal's recorded_by trio -- rounds 1-7
                    # required only a non-empty string.
                    _audit_row = self._store.fetch_one(
                        "failed_attempt_audit_record",
                        {"failed_audit_id":
                         terminal_row["failure_audit_ref"]})
                    if _audit_row is None or \
                            _audit_row["attempt_id"] != \
                            attempt["attempt_id"] or \
                            _audit_row["command_id"] != \
                            attempt["command_id"] or \
                            _audit_row[
                                "environment_binding_digest"] != \
                            self._binding.binding_digest or \
                            _audit_row["principal_id"] != \
                            terminal_row[
                                "recorded_by_principal_id"] or \
                            _audit_row["principal_kind"] != \
                            terminal_row[
                                "recorded_by_principal_kind"] or \
                            _audit_row[
                                "principal_verified_identity_ref"] \
                            != terminal_row[
                                "recorded_by_verified_identity_ref"]:
                        reason = ("result-event-failure-audit-"
                                  "binding-mismatch")
                    elif _status == "BLOCKED" and \
                            _audit_row["attempt_kind"] != \
                            "COMMAND_ATTEMPT":
                        # Round-9 item 2 (comment 7857898065):
                        # on the BLOCKED side the bound audit row
                        # must be a command attempt's audit -- a
                        # row written for a non-attempt subject
                        # (attempt_kind NONE) whose binding fields
                        # all match must not carry the replay.
                        # (A FAILED terminal's bound row receives
                        # the same three checks in
                        # _verify_failed_evidence, which every
                        # FAILED consumption path runs over the
                        # full evidence set; BLOCKED has no
                        # evidence-set leg, so its binding leg
                        # carries them -- the asymmetry the item
                        # named.)
                        reason = ("result-event-failure-audit-"
                                  "kind-mismatch")
                    elif _status == "BLOCKED" and \
                            _audit_row["failure_outcome"] != _status:
                        # Round-9 item 2: the bound row's outcome
                        # must equal the terminal's status -- a
                        # FAILED-outcome audit row must not carry
                        # a BLOCKED terminal.
                        reason = ("result-event-failure-audit-"
                                  "outcome-mismatch")
                    elif _status == "BLOCKED" and \
                            _audit_row["failure_class"] != \
                            "EXECUTION_FAILURE":
                        # Round-10 item 1 (comment 7858404770):
                        # the bound row must be an execution
                        # failure's audit -- both legitimate BLOCKED
                        # finalisation writes pin failure_class
                        # EXECUTION_FAILURE, while this function's
                        # own FOREIGN_OBJECT_REFUSAL audits carry
                        # ADMISSION_REJECTION with attempt_kind
                        # COMMAND_ATTEMPT, outcome BLOCKED, full
                        # binding and a self-consistent digest, so
                        # rounds 1-9 let a refusal audit named by
                        # failure_audit_ref pose as the terminal's
                        # evidence and carry the replay.  The
                        # refusal reason stays independent (class-
                        # mismatch), matching this leg's per-field
                        # style (kind / outcome / digest above):
                        # the refusal audit's detail ref names the
                        # exact field that failed.
                        reason = ("result-event-failure-audit-"
                                  "class-mismatch")
                    elif _status == "BLOCKED" and \
                            not _audit_row["rollback_confirmed"]:
                        # Round-10 item 1: a BLOCKED terminal is
                        # believed only once the bound row confirms
                        # its rollback -- both legitimate writes
                        # pin rollback_confirmed True, so an
                        # unconfirmed row is not terminal evidence
                        # even with every other field bound.
                        reason = ("result-event-failure-audit-"
                                  "rollback-mismatch")
                    elif _status == "BLOCKED":
                        # Round-9 item 2: the bound row's
                        # audit_digest is recomputed over the
                        # frozen FailedAttemptAuditRecord field
                        # set -- rounds 1-8 believed the row on
                        # its binding fields alone, so an
                        # otherwise bound row with a forged
                        # digest replayed (BLOCKED had no second
                        # evidence leg at all).
                        _audit_fields = {
                            "attempt_id": _audit_row["attempt_id"],
                            "attempt_kind":
                                _audit_row["attempt_kind"],
                            "command_id": _audit_row["command_id"],
                            "environment_binding": self._binding,
                            "failed_audit_id":
                                _audit_row["failed_audit_id"],
                            "failure_class":
                                _audit_row["failure_class"],
                            "failure_code":
                                _audit_row["failure_code"],
                            "failure_detail_ref":
                                _audit_row["failure_detail_ref"],
                            "failure_outcome":
                                _audit_row["failure_outcome"],
                            "observed_at":
                                _audit_row["observed_at"],
                            "principal_id":
                                _audit_row["principal_id"],
                            "principal_kind":
                                _audit_row["principal_kind"],
                            "principal_verified_identity_ref":
                                _audit_row[
                                    "principal_verified_identity_ref"],
                            "production_manifest_ref":
                                _audit_row[
                                    "production_manifest_ref"],
                            "request_ref": _audit_row["request_ref"],
                            "rollback_confirmed":
                                _audit_row["rollback_confirmed"],
                        }
                        if digest_of("FailedAttemptAuditRecord",
                                     _audit_fields) != \
                                _audit_row["audit_digest"]:
                            reason = ("result-event-failure-audit-"
                                      "digest-mismatch")
        if reason is not None:
            try:
                self._failed_audit(
                    command_id=attempt["command_id"],
                    attempt_id=attempt["attempt_id"],
                    attempt_kind="COMMAND_ATTEMPT",
                    failure_class="ADMISSION_REJECTION",
                    failure_code="FOREIGN_OBJECT_REFUSAL",
                    failure_outcome="BLOCKED",
                    failure_detail_ref=(
                        f"SS3.13:step3-attempt-identity:{reason}"),
                    principal=auditor, rollback_confirmed=True)
            except CmdUniqueViolation:
                # Round-10 item 1 companion: the (attempt_id,
                # failure_class) unique index admits ONE
                # ADMISSION_REJECTION audit per attempt, and the
                # very row this leg refuses can occupy that slot
                # (a refusal-shaped audit bound as the terminal's
                # evidence -- the round-10 counterexample).  The
                # refusal must still surface as the contract error
                # below, never as a raw store error; the occupying
                # row is itself an admission-rejection audit for
                # this attempt, so the refusal stands on that
                # existing audit record.  If no such row occupies
                # the slot, the violation came from elsewhere and
                # is re-raised untouched.
                _occupying = self._store.fetch_rows(
                    "failed_attempt_audit_record",
                    {"attempt_id": attempt["attempt_id"],
                     "failure_class": "ADMISSION_REJECTION"})
                if not _occupying:
                    raise
            raise CmdContractError(
                "a terminal attempt under this command does not "
                f"verify ({reason}): its executor registration or "
                "its digests do not recompute; foreign-object "
                "refusal, replay refused (SS3.13 step 3, round-6 "
                "supplement item 2)")

    def _verify_failed_evidence(self, evidence, *, command_id: str,
                                attempt_id: str, auditor,
                                terminal_row=None) -> None:
        """Round-7 item 3 (comment 7840228757): every FAILED
        rollback-evidence row is verified before it is believed --
        binding (command / attempt), environment, the principal's
        registration resolved with the CMD_FAILURE_AUDITOR role
        pinned, and the audit_digest recomputed over the frozen
        FailedAttemptAuditRecord field set.  Rounds 1-6 checked
        existence (and, from round 6, the principal's identity ref
        alone), so a self-consistent forged evidence row -- or one
        naming this attempt under a foreign command -- passed.
        A mismatch leaves a FOREIGN_OBJECT_REFUSAL audit and
        refuses the consumption."""
        if terminal_row is not None:
            # Round-8 item 4 (comment 7857299069): the evidence set
            # must actually contain the row the terminal event
            # names (failed_audit_id == the terminal's
            # failure_audit_ref), and that row's principal trio
            # must equal the terminal's recorded_by trio.  Rounds
            # 1-7 verified the evidence rows in isolation, so a
            # terminal naming an arbitrary audit id -- or an
            # evidence row written by a different principal than
            # the one recorded on the terminal -- verified.
            _ref = terminal_row["failure_audit_ref"]
            _referenced = [e for e in evidence
                           if e["failed_audit_id"] == _ref]
            _bind_reason = None
            if not _ref or not _referenced:
                _bind_reason = \
                    "failed-evidence-audit-ref-binding-mismatch"
            elif any(
                    e["principal_id"] !=
                    terminal_row["recorded_by_principal_id"] or
                    e["principal_kind"] !=
                    terminal_row["recorded_by_principal_kind"] or
                    e["principal_verified_identity_ref"] !=
                    terminal_row[
                        "recorded_by_verified_identity_ref"]
                    for e in _referenced):
                _bind_reason = \
                    "failed-evidence-recorded-by-mismatch"
            if _bind_reason is not None:
                self._failed_audit(
                    command_id=command_id, attempt_id=attempt_id,
                    attempt_kind="COMMAND_ATTEMPT",
                    failure_class="ADMISSION_REJECTION",
                    failure_code="FOREIGN_OBJECT_REFUSAL",
                    failure_outcome="BLOCKED",
                    failure_detail_ref=(
                        "SS3.13:step3-failed-evidence-"
                        + _bind_reason),
                    principal=auditor, rollback_confirmed=True)
                raise CmdContractError(
                    "a FAILED attempt's rollback evidence does not "
                    f"verify ({_bind_reason}); foreign-object "
                    "refusal (SS3.13 step 3, round-8 item 4)")
        for ev in evidence:
            reason = None
            principal_leg = False
            if ev["command_id"] != command_id or \
                    ev["attempt_id"] != attempt_id:
                reason = "failed-evidence-binding-mismatch"
            elif ev["environment_binding_digest"] != \
                    self._binding.binding_digest:
                reason = "failed-evidence-environment-mismatch"
            elif ev["attempt_kind"] != "COMMAND_ATTEMPT":
                # Round-8 item 4: the evidence row's attempt_kind
                # is part of the verified field set, not a free
                # label -- a row written for a non-attempt subject
                # must not serve as an attempt's rollback evidence.
                reason = "failed-evidence-attempt-kind-mismatch"
            elif ev["failure_outcome"] != "FAILED":
                # Round-8 item 4: a FAILED attempt's evidence
                # carries failure_outcome FAILED; a row finalised
                # under a different outcome (e.g. the BLOCKED
                # outcome of a blocked finalisation) is a different
                # terminal's evidence and must not be consumed here.
                reason = "failed-evidence-failure-outcome-mismatch"
            else:
                reason = self._check_identity_registration(
                    identity_ref=ev[
                        "principal_verified_identity_ref"],
                    principal_id=ev["principal_id"],
                    principal_kind=ev["principal_kind"],
                    expected_kind="CMD_FAILURE_AUDITOR")
                principal_leg = reason is not None
            if reason is None:
                ev_fields = {
                    "attempt_id": ev["attempt_id"],
                    "attempt_kind": ev["attempt_kind"],
                    "command_id": ev["command_id"],
                    "environment_binding": self._binding,
                    "failed_audit_id": ev["failed_audit_id"],
                    "failure_class": ev["failure_class"],
                    "failure_code": ev["failure_code"],
                    "failure_detail_ref": ev["failure_detail_ref"],
                    "failure_outcome": ev["failure_outcome"],
                    "observed_at": ev["observed_at"],
                    "principal_id": ev["principal_id"],
                    "principal_kind": ev["principal_kind"],
                    "principal_verified_identity_ref":
                        ev["principal_verified_identity_ref"],
                    "production_manifest_ref":
                        ev["production_manifest_ref"],
                    "request_ref": ev["request_ref"],
                    "rollback_confirmed": ev["rollback_confirmed"],
                }
                if digest_of("FailedAttemptAuditRecord", ev_fields) != \
                        ev["audit_digest"]:
                    reason = "failed-evidence-digest-mismatch"
            if reason is not None:
                self._failed_audit(
                    command_id=command_id, attempt_id=attempt_id,
                    attempt_kind="COMMAND_ATTEMPT",
                    failure_class="ADMISSION_REJECTION",
                    failure_code="FOREIGN_OBJECT_REFUSAL",
                    failure_outcome="BLOCKED",
                    failure_detail_ref=(
                        "SS3.13:step3-failed-evidence-"
                        + ("principal:" if principal_leg else "")
                        + reason),
                    principal=auditor, rollback_confirmed=True)
                raise CmdContractError(
                    "a FAILED attempt's rollback evidence does not "
                    f"verify ({reason}); foreign-object refusal "
                    "(SS3.13 step 3, round-7 item 3)")

    def reject_permanently_blocked(self, *, command_kind: str,
                                   actor: dict) -> dict:
        """Admission rejection for a permanently blocked kind with no
        draft path exercised (SS5.4 / SS8.2): an ADMISSION_REJECTION
        audit written by the failure auditor, nothing else.  CHANGE_SCOPE
        reaches this point only as a bare admission attempt; REVOKE /
        DELIST probe drafts are refused by their own four entries."""
        actor = self._verify(actor, "CMD_FAILURE_AUDITOR")
        if command_kind not in PERMANENTLY_BLOCKED_KINDS:
            raise CmdContractError(f"{command_kind} is not permanently blocked")
        return self._failed_audit(
            command_id=None, attempt_id=None, attempt_kind="NONE",
            failure_class="ADMISSION_REJECTION",
            failure_code="PERMANENTLY_BLOCKED_COMMAND",
            failure_outcome="BLOCKED",
            failure_detail_ref=f"SS5.4:{command_kind}",
            principal=actor, rollback_confirmed=True)

    def execute(self, *, command_id: str, executor: dict, auditor: dict,
                builder: dict) -> dict:
        """Execution entry, SS4.5 / SS3.13 order (five steps, verbatim).

        1 identity / environment; 2 foreign-digest refusal by execution
        key; 3 idempotent close-out (APPLIED receipt, terminal states,
        COMMIT_UNKNOWN / APPLYING / unproven FAILED -> SS7.11, never a
        new attempt); 4 queue-state re-check on the new-write path only;
        5 recoverable gates, then digest equality and the CAS predicate
        with draft-derived guard domains.  Slice 1 registers no domain
        executor: a command that passes every gate fails closed at the
        write-set stage BEFORE any attempt row exists.  Deterministic
        rejections (digest mismatch, CAS conflict) are finalised by the
        failure auditor under the environment lock.
        """
        executor = self._verify(executor, "CMD_EXECUTOR")
        auditor = self._verify(auditor, "CMD_FAILURE_AUDITOR")
        builder = self._verify(builder, "CMD_DRAFT_BUILDER")
        draft = self._store.fetch_one("command_draft",
                                      {"command_id": command_id})
        if draft is None:
            raise CmdContractError(f"unknown draft {command_id}")
        command_kind = draft["command_kind"]
        if command_kind in PERMANENTLY_BLOCKED_KINDS:
            # Round-2 item 5: the full permanently blocked set is
            # refused at this entry too (CHANGE_SCOPE in depth, not
            # only the two probe kinds).
            self._failed_audit(
                command_id=command_id, attempt_id=None, attempt_kind="NONE",
                failure_class="ADMISSION_REJECTION",
                failure_code="PERMANENTLY_BLOCKED_COMMAND",
                failure_outcome="BLOCKED",
                failure_detail_ref=f"SS5.4:{command_kind}",
                principal=auditor, rollback_confirmed=True)
            raise CmdContractError(
                f"{command_kind} execution entry is permanently BLOCKED "
                "(SS3.5 / SS5.4); admission rejection audited, nothing "
                "else written")
        if command_kind in _GATED_KINDS and not SLICE2_ROOT_GRID_LANDED:
            raise CmdContractError(
                f"{command_kind} execution is hard-gated: "
                f"{ESTABLISH_RESTART_GATE} (issue #15 ruling)")
        approval = self._store.fetch_one(
            "owner_approval_record",
            {"environment_binding_digest": self._binding.binding_digest,
             "command_id": command_id})
        if approval is None:
            raise CmdContractError(
                "no approval record; execution admission rejected "
                "(SS4.5 step 1)")
        # S2: the execution key derives from the approval record's
        # persisted approved_command_item_id column (read back), not
        # from a caller-side assumption that it equals command_id.
        # Round-3 S2: the read-back value is now VERIFIED against
        # command_id before the key is derived -- round 2 read it
        # back but never compared it, so a divergent stored value
        # silently swapped the execution key and bypassed every
        # object registered under the true key.  In slice 1 a single
        # command's approved item id is identically its command_id;
        # any other stored value is a consistency violation and the
        # entry fails closed before any object is touched.
        if approval["approved_command_item_id"] != command_id:
            raise CmdContractError(
                "approval approved_command_item_id readback "
                f"{approval['approved_command_item_id']!r} does not "
                f"equal command_id {command_id!r}; execution key "
                "derivation refused (SS3.13 / round-3 S2)")
        # Slice-2 fix round item 12 (comment 7860352069): the
        # execution entry refuses group-shaped and catchup-locked
        # drafts in plain text, through the audited deterministic
        # rejection trio.  register_draft / approve refuse these
        # shapes at their entries, but a planted or stored row must
        # not slip past execute and be APPLIED as a single command
        # with its group identity erased.
        _draft_payload = draft.get("payload") or {}
        if draft.get("command_group_id") is not None or \
                _draft_payload.get("catchup_locked"):
            return self._deterministic_rejection(
                draft=draft, approval=approval, executor=executor,
                auditor=auditor,
                failure_code="GROUP_OR_CATCHUP_EXECUTION_FORBIDDEN",
                detail_ref="SS3.2/SS3.12:group-or-catchup-execution-"
                           "fail-closed")
        key = execution_idempotency_key(
            approval["approval_id"], approval["approved_command_item_id"])
        # Step 2: foreign-digest refusal.  Round-2 item 14: the scan
        # covers the approval record and every owner decision event as
        # well as the ledger / attempts / receipt, and it runs BEFORE
        # every step-3 terminal short-circuit.  Round 1 never compared
        # the approval or decision ledgers, and its command_ledger
        # branch compared a column the ledger row did not carry (a
        # dead leg: row.get returned None and the check skipped).
        registered = [("owner_approval_record", approval)]
        ledger_row = self._store.fetch_one(
            "command_ledger", {"execution_idempotency_key": key})
        if ledger_row is not None:
            registered.append(("command_ledger", ledger_row))
        for attempt in self._store.fetch_rows(
                "command_attempt", {"execution_idempotency_key": key}):
            registered.append(("command_attempt", attempt))
        receipt = self._store.fetch_one(
            "applied_command_receipt",
            {"execution_idempotency_key": key})
        if receipt is not None:
            registered.append(("applied_command_receipt", receipt))
        for event in self._store.fetch_rows(
                "owner_decision_event",
                {"approval_ref": approval["approval_id"]}):
            registered.append(("owner_decision_event", event))
        for source, row in registered:
            row_digest = row.get("command_digest")
            if row_digest is None or \
                    row_digest != draft["command_digest"]:
                # Round-3 item 14: a MISSING digest is a refusal, not
                # a skip.  The CommandLedger.command_digest column is
                # nullable and no slice-1 writer fills it, so round 2's
                # "is not None" guard silently skipped the ledger leg
                # of this scan entirely; an absent digest can no
                # longer wave a foreign object through.
                self._failed_audit(
                    command_id=command_id, attempt_id=None,
                    attempt_kind="NONE",
                    failure_class="ADMISSION_REJECTION",
                    failure_code="FOREIGN_DIGEST_REFUSAL",
                    failure_outcome="BLOCKED",
                    failure_detail_ref="SS3.13:step2-foreign-digest",
                    principal=auditor, rollback_confirmed=True)
                raise CmdContractError(
                    "execution key already registered with a different "
                    "or missing command digest; foreign-digest "
                    "refusal, original objects untouched (SS3.13 "
                    "step 2)")
            if source in ("command_ledger", "applied_command_receipt"):
                # Round-3 item 14: the ledger / receipt identity
                # fields are verified in full -- command_id,
                # approval_ref and environment binding must all name
                # THIS command, THIS approval and THIS environment.
                # Round 2 compared only the digest, so a foreign
                # ledger row plus a matching foreign receipt planted
                # under this execution key could be replayed as this
                # command's APPLIED objects at step 3.
                identity_mismatch = []
                if row["command_id"] != command_id:
                    identity_mismatch.append("command_id")
                if row["approval_ref"] != approval["approval_id"]:
                    identity_mismatch.append("approval_ref")
                if row["environment_binding_digest"] != \
                        self._binding.binding_digest:
                    identity_mismatch.append("environment_binding_digest")
                if identity_mismatch:
                    self._failed_audit(
                        command_id=command_id, attempt_id=None,
                        attempt_kind="NONE",
                        failure_class="ADMISSION_REJECTION",
                        failure_code="FOREIGN_OBJECT_REFUSAL",
                        failure_outcome="BLOCKED",
                        failure_detail_ref=(
                            "SS3.13:step2-foreign-object:"
                            + ",".join(identity_mismatch)),
                        principal=auditor, rollback_confirmed=True)
                    raise CmdContractError(
                        f"{source} registered under this execution key "
                        f"belongs to a different object: identity "
                        f"fields {identity_mismatch} do not match "
                        "this command / approval / environment; "
                        "foreign-object refusal, original objects "
                        "untouched (SS3.13 step 2)")
            if source == "command_attempt":
                # Round-5 group 5 (comment 7838017353): SS3.13 step 2
                # identity-checks attempt rows too.  Rounds 1-4
                # digest-checked attempts but never compared their
                # command_id / environment, so an attempt planted
                # under this execution key for a DIFFERENT command
                # (or a foreign environment) passed step 2 and could
                # surface at step 3 as this command's terminal
                # state.
                if row["command_id"] != command_id or \
                        row["environment_binding_digest"] != \
                        self._binding.binding_digest:
                    self._failed_audit(
                        command_id=command_id, attempt_id=None,
                        attempt_kind="NONE",
                        failure_class="ADMISSION_REJECTION",
                        failure_code="FOREIGN_OBJECT_REFUSAL",
                        failure_outcome="BLOCKED",
                        failure_detail_ref=(
                            "SS3.13:step2-foreign-object:"
                            "command_attempt:"
                            f"{row['attempt_id']}"),
                        principal=auditor, rollback_confirmed=True)
                    raise CmdContractError(
                        "an attempt registered under this execution "
                        "key belongs to a different command or "
                        "environment; foreign-object refusal, "
                        "original objects untouched (SS3.13 step 2)")
            if source == "owner_decision_event":
                # Round-4 group 5: decision events are identity-checked
                # in step 2 as well -- command_id and environment must
                # name THIS command and THIS environment (round 3
                # compared only their digest).
                if row["command_id"] != command_id or \
                        row["environment_binding_digest"] != \
                        self._binding.binding_digest:
                    self._failed_audit(
                        command_id=command_id, attempt_id=None,
                        attempt_kind="NONE",
                        failure_class="ADMISSION_REJECTION",
                        failure_code="FOREIGN_OBJECT_REFUSAL",
                        failure_outcome="BLOCKED",
                        failure_detail_ref=(
                            "SS3.13:step2-foreign-object:"
                            "owner_decision_event"),
                        principal=auditor, rollback_confirmed=True)
                    raise CmdContractError(
                        "an owner decision event under this approval "
                        "belongs to a different command or "
                        "environment; foreign-object refusal "
                        "(SS3.13 step 2)")
        # Round-4 group 5: EVERY attempt registered under this
        # command_id is key-checked in step 2.  Round 3 scanned
        # attempts by execution key only, so an attempt carrying this
        # command_id but a DIFFERENT key (or a foreign environment)
        # was invisible to step 2 and could surface at step 3 as a
        # same-command terminal state.
        for attempt in self._store.fetch_rows(
                "command_attempt", {"command_id": command_id}):
            if attempt["execution_idempotency_key"] != key or \
                    attempt["environment_binding_digest"] != \
                    self._binding.binding_digest:
                self._failed_audit(
                    command_id=command_id, attempt_id=None,
                    attempt_kind="NONE",
                    failure_class="ADMISSION_REJECTION",
                    failure_code="FOREIGN_OBJECT_REFUSAL",
                    failure_outcome="BLOCKED",
                    failure_detail_ref=(
                        "SS3.13:step2-attempt-key-mismatch:"
                        f"{attempt['attempt_id']}"),
                    principal=auditor, rollback_confirmed=True)
                raise CmdContractError(
                    "an attempt registered under this command_id "
                    "carries a different execution key or "
                    "environment; foreign-object refusal (SS3.13 "
                    "step 2)")
        # Step 3: idempotent close-out (SS3.13 table order; round-2
        # items 15/16).  Attempt state derives from ALL result events;
        # residue (unclosed COMMIT_UNKNOWN / APPLYING) outranks the
        # terminal replays below.
        attempts = self._store.fetch_rows(
            "command_attempt", {"command_id": command_id})
        # Round-4 group 6: derivation order is deterministic
        # (attempt_started_at, attempt_id); round 3 consumed the
        # store's unordered fetch directly.
        attempts.sort(key=lambda a: (a["attempt_started_at"],
                                     a["attempt_id"]))
        derived = []
        for attempt in attempts:
            status, terminal_row, _rows = self._derive_attempt(
                attempt["attempt_id"])
            derived.append((attempt, status, terminal_row))
        # Round-6 supplement item 2: every TERMINAL attempt is
        # identity- and digest-verified before the scan (and any
        # replay branch) consumes it as evidence.
        for _attempt, _status, _terminal_row in derived:
            if _status in ("SUCCEEDED", "BLOCKED", "FAILED"):
                self._verify_terminal_attempt(
                    _attempt, _terminal_row, auditor=auditor)
        residue = [d for d in derived if d[1] == "APPLYING"]
        unclosed_cu = [d for d in derived if d[1] == "COMMIT_UNKNOWN"]
        # Round-4 group 6: the dual-terminal / consistency scan over
        # ALL attempts runs BEFORE the APPLIED, withdrawn and
        # NOT_APPROVED replay branches below.  Round 3 ran its
        # consistency scan only after those three branches, so a
        # SUCCEEDED attempt with no ledger row (or a FAILED attempt
        # with no rollback evidence) sitting next to withdrawn or
        # applied objects was masked by the replay and never
        # surfaced.  A FAILED attempt WITH rollback evidence is the
        # one retryable predecessor and passes the scan.
        for attempt, status, terminal_row in derived:
            if status == "SUCCEEDED" and \
                    not (ledger_row is not None and receipt is not None):
                raise CmdContractError(
                    "attempt SUCCEEDED but no CommandLedger row "
                    "exists; consistency violation, fail-closed "
                    "(SS3.13 step 3)")
            if status == "FAILED":
                evidence = self._store.fetch_rows(
                    "failed_attempt_audit_record",
                    {"attempt_id": attempt["attempt_id"],
                     "failure_class": "EXECUTION_FAILURE",
                     "rollback_confirmed": True})
                if not evidence:
                    raise CmdContractError(
                        "FAILED attempt without rollback_confirmed="
                        "True audit evidence; SS7.11 reconciliation "
                        "is mandatory (SS3.13 step 3)")
                # Round-6 supplement item 2: the rollback evidence
                # is only as good as its principal -- each evidence
                # row's principal identity registration is resolved
                # and compared before the evidence is believed.
                # Round-7 item 3: the verification is completed by
                # _verify_failed_evidence (binding / environment /
                # role-pinned principal / audit_digest recompute).
                self._verify_failed_evidence(
                    evidence, command_id=command_id,
                    attempt_id=attempt["attempt_id"], auditor=auditor,
                    terminal_row=terminal_row)
        withdrawn = self._store.fetch_rows(
            "owner_decision_event",
            {"approval_ref": approval["approval_id"],
             "decision_kind": "WITHDRAW_BEFORE_EXECUTION"})
        # Round-5 group 6 close-out (comment 7838017353): the scan
        # also covers the mutually exclusive terminal pairs the
        # round-4 branches could still mask -- a CommandLedger row
        # coexisting with a withdrawal, a BLOCKED terminal whose
        # attempt_termination_kind is not the withdrawn closure coexisting
        # with a withdrawal, ANY attempt row on a NOT_APPROVED
        # command, a BLOCKED terminal coexisting with a ledger row,
        # and ledger / receipt rows whose command_id is not this
        # command.  A BLOCKED terminal closed AS
        # WITHDRAWN_BEFORE_COMMIT next to a withdrawal event is the
        # one legal withdrawn closure and passes.
        for _obj_name, _obj in (("command_ledger", ledger_row),
                                ("applied_command_receipt", receipt)):
            if _obj is not None and _obj["command_id"] != command_id:
                raise CmdContractError(
                    f"a {_obj_name} row under this execution key "
                    "names a different command_id; consistency "
                    "violation, fail-closed (SS3.13 step 3, "
                    "round-5 group 6)")
        if ledger_row is not None and withdrawn:
            raise CmdContractError(
                "a CommandLedger row coexists with a "
                "WITHDRAW_BEFORE_EXECUTION decision; consistency "
                "violation, fail-closed (SS3.13 step 3, round-5 "
                "group 6)")
        if withdrawn and any(
                status == "BLOCKED" and
                (terminal_row or {}).get("attempt_termination_kind") !=
                "WITHDRAWN_BEFORE_COMMIT"
                for _a, status, terminal_row in derived):
            # Round-7 item 1 (comment 7840228757): the field read
            # here is attempt_termination_kind.  Rounds 1-6 read a
            # non-existent "termination_kind" key, so the comparison
            # was always None and a legal BLOCKED terminal closed AS
            # WITHDRAWN_BEFORE_COMMIT was misread as a foreign
            # closure -- the withdrawn idempotent replay below was
            # refused and the pair was reported as a consistency
            # violation.
            raise CmdContractError(
                "a BLOCKED terminal not closed as "
                "WITHDRAWN_BEFORE_COMMIT coexists with a "
                "withdrawal decision; consistency violation, "
                "fail-closed (SS3.13 step 3, round-5 group 6)")
        if approval["approval_decision"] == "NOT_APPROVED" and derived:
            raise CmdContractError(
                "a NOT_APPROVED command carries attempt rows; "
                "consistency violation, fail-closed (SS3.13 step 3, "
                "round-5 group 6)")
        if ledger_row is not None and any(
                status == "BLOCKED" for _a, status, _t in derived):
            raise CmdContractError(
                "a BLOCKED terminal attempt coexists with a "
                "CommandLedger row; consistency violation, "
                "fail-closed (SS3.13 step 3, round-5 group 6)")
        # Round-6 group 6: the scan is completed on the two axes
        # round 5 left open.  (a) A NOT_APPROVED command carrying
        # APPLIED objects with NO attempt rows at all previously
        # fell into the APPLIED branch below and replayed APPLIED.
        # (b) The step-2 / step-3 reads key on the execution key,
        # so a ledger / receipt row registered under THIS
        # command_id but a DIFFERENT execution key was invisible
        # here, and a BLOCKED or withdrawn replay masked the second
        # terminal state.
        if approval["approval_decision"] == "NOT_APPROVED" and \
                (ledger_row is not None or receipt is not None):
            raise CmdContractError(
                "a NOT_APPROVED command carries APPLIED objects "
                "(CommandLedger / AppliedCommandReceipt); "
                "consistency violation, fail-closed (SS3.13 "
                "step 3, round-6 group 6)")
        for _obj_name, _obj_table in (
                ("command_ledger", "command_ledger"),
                ("applied_command_receipt",
                 "applied_command_receipt")):
            for _obj in self._store.fetch_rows(
                    _obj_table, {"command_id": command_id}):
                if _obj["execution_idempotency_key"] != key:
                    raise CmdContractError(
                        f"a {_obj_name} row registered under this "
                        "command_id carries a different execution "
                        "key; a dual-terminal state must not be "
                        "masked by a replay, consistency violation, "
                        "fail-closed (SS3.13 step 3, round-6 "
                        "group 6)")
        # Round-7 item 1 (comment 7840228757): the scan also
        # covers the NOT_APPROVED + WITHDRAWN pair with NO attempt
        # rows.  Rounds 1-6 checked NOT_APPROVED against attempts
        # and against APPLIED objects, but a NOT_APPROVED command
        # carrying only a withdrawal event fell into the withdrawn
        # branch below and replayed WITHDRAWN, masking the
        # NOT_APPROVED terminal.
        if approval["approval_decision"] == "NOT_APPROVED" and \
                withdrawn:
            raise CmdContractError(
                "a NOT_APPROVED command carries a "
                "WITHDRAW_BEFORE_EXECUTION decision; the "
                "withdrawal must not mask the NOT_APPROVED "
                "terminal, consistency violation, fail-closed "
                "(SS3.13 step 3, round-7 item 1)")
        # Round-7 supplement item 1 (comment 7840250862): the scan
        # runs on the approval_ref axis too.  The step-2 / step-3
        # reads key on the execution key and on command_id, so an
        # APPLIED object planted with approval_ref = THIS approval
        # but a foreign command_id / execution key was invisible
        # on both axes and could be masked by a BLOCKED /
        # WITHDRAWN / NOT_APPROVED replay (or, with no terminal
        # state at all, execute walked into the CAS stage and
        # burned a second terminal next to it).
        for _obj_name, _obj_table in (
                ("command_ledger", "command_ledger"),
                ("applied_command_receipt",
                 "applied_command_receipt")):
            for _obj in self._store.fetch_rows(
                    _obj_table,
                    {"approval_ref": approval["approval_id"]}):
                if _obj["command_id"] != command_id or \
                        _obj["execution_idempotency_key"] != key:
                    raise CmdContractError(
                        f"a {_obj_name} row registered under this "
                        "approval_ref names a different command_id "
                        "or carries a different execution key; a "
                        "dual-terminal state must not be masked "
                        "by a replay, consistency violation, "
                        "fail-closed (SS3.13 step 3, round-7 "
                        "supplement item 1)")
        self._check_withdrawal_events(withdrawn,
                                      command_id=command_id)
        # Round-6 supplement item 3 (comment 7839640833): the
        # withdrawal set above is keyed by approval_ref, so a
        # withdrawal event whose approval_ref was planted to a
        # foreign value is INVISIBLE to it and execute could walk
        # into the CAS stage and burn a second terminal next to the
        # withdrawal.  The scan therefore also runs on the
        # command_id axis: any WITHDRAW event registered under this
        # command_id must carry THIS approval's ref.
        for _wev in self._store.fetch_rows(
                "owner_decision_event",
                {"command_id": command_id,
                 "decision_kind": "WITHDRAW_BEFORE_EXECUTION"}):
            if _wev["approval_ref"] != approval["approval_id"]:
                raise CmdContractError(
                    "a WITHDRAW_BEFORE_EXECUTION decision event "
                    "registered under this command_id carries a "
                    "different approval_ref; the withdrawal is "
                    "invisible to the approval-keyed read and must "
                    "not be bypassed, consistency violation, "
                    "fail-closed (SS3.10 / SS3.13 step 3, round-6 "
                    "supplement item 3)")
        if ledger_row is not None and receipt is not None:
            # SS3.13 row 2: APPLIED with residue -- the residue is
            # closed by a SUCCEEDED result event written by the
            # original executor against the applied receipt, then the
            # original receipt is replayed.
            if unclosed_cu:
                raise CmdContractError(
                    "APPLIED objects coexist with an unclosed "
                    "COMMIT_UNKNOWN attempt; SS7.11 reconciliation is "
                    "mandatory, fail-closed (SS3.13 step 3)")
            if residue:
                # Round-3 item 15: the residue closure now runs
                # inside ONE transaction under the environment single
                # lock, re-derives the residue inside the lock, and
                # records each SUCCEEDED event by the attempt's
                # ORIGINAL executor (rebuilt from the attempt row and
                # re-verified), never by the current caller.  Round 2
                # wrote the events lock-free with recorded_by = the
                # calling executor, so a different executor replaying
                # the APPLIED objects raised on the SS3.4 pairing
                # check, and two concurrent replays could collide on
                # the terminal-result unique index and surface a raw
                # store error; a uniqueness collision now resolves to
                # the APPLIED replay below instead.
                try:
                    with self._store.transaction():
                        self._store.acquire_environment_lock(
                            environment_lock_key(
                                self._binding.binding_digest))
                        # Round-4 group 6: the closure's genuineness
                        # is re-verified inside the lock -- the
                        # ledger / receipt pair must still resolve to
                        # the very rows step 2 identity-checked, and
                        # an in-lock COMMIT_UNKNOWN is never silently
                        # skipped by the closure loop.
                        locked_ledger = self._store.fetch_one(
                            "command_ledger",
                            {"execution_idempotency_key": key})
                        locked_receipt = self._store.fetch_one(
                            "applied_command_receipt",
                            {"execution_idempotency_key": key})
                        if locked_ledger is None or \
                                locked_receipt is None or \
                                locked_ledger["command_id"] != \
                                command_id or \
                                locked_ledger["command_digest"] != \
                                draft["command_digest"] or \
                                locked_ledger["approval_ref"] != \
                                approval["approval_id"] or \
                                locked_ledger[
                                    "environment_binding_digest"] != \
                                self._binding.binding_digest or \
                                locked_receipt["command_id"] != \
                                command_id or \
                                locked_receipt["approval_ref"] != \
                                approval["approval_id"] or \
                                locked_receipt[
                                    "environment_binding_digest"] != \
                                self._binding.binding_digest or \
                                locked_receipt["command_digest"] != \
                                draft["command_digest"] or \
                                locked_receipt["receipt_id"] != \
                                receipt["receipt_id"]:
                            raise CmdContractError(
                                "the APPLIED objects changed under "
                                "the environment lock; residue "
                                "closure refused (SS3.13 step 3)")
                        # Round-6 group 6: no row under this
                        # command_id may carry a different execution
                        # key while the closure runs.
                        for _obj_table in ("command_ledger",
                                           "applied_command_receipt"):
                            for _obj in self._store.fetch_rows(
                                    _obj_table,
                                    {"command_id": command_id}):
                                if _obj[
                                        "execution_idempotency_key"] \
                                        != key:
                                    raise CmdContractError(
                                        "a row under this "
                                        "command_id carries a "
                                        "different execution key "
                                        "inside the lock; residue "
                                        "closure refused (SS3.13 "
                                        "step 3, round-6 group 6)")
                        # Round-8 item 1: the approval_ref axis
                        # is rescanned inside this lock too (the
                        # leg previously rescanned key and
                        # command_id only).
                        self._check_approval_axis(
                            approval=approval, command_id=command_id,
                            key=key,
                            context="inside the APPLIED residue "
                                    "closure lock")
                        # Round-7 items 2/5 (comment 7840228757):
                        # the withdrawal set is re-checked inside
                        # the lock on BOTH axes -- a withdrawal
                        # landing in the gap (or planted past the
                        # step-3 pre-scan) must not let the closure
                        # replay APPLIED over it.
                        if self._store.fetch_rows(
                                "owner_decision_event",
                                {"approval_ref":
                                 approval["approval_id"],
                                 "decision_kind":
                                 "WITHDRAW_BEFORE_EXECUTION"}):
                            raise CmdContractError(
                                "a withdrawal decision exists "
                                "inside the environment lock; "
                                "residue closure refused (SS3.10 "
                                "/ SS3.13 step 3, round-7 item 2)")
                        for _wev in self._store.fetch_rows(
                                "owner_decision_event",
                                {"command_id": command_id,
                                 "decision_kind":
                                 "WITHDRAW_BEFORE_EXECUTION"}):
                            if _wev["approval_ref"] != \
                                    approval["approval_id"]:
                                raise CmdContractError(
                                    "a WITHDRAW decision event "
                                    "under this command_id carries "
                                    "a different approval_ref "
                                    "inside the lock; residue "
                                    "closure refused (SS3.10 / "
                                    "SS3.13 step 3, round-7 "
                                    "item 5)")
                        # Round-8 item 2: the attempt set is
                        # fetched on both axes and bound to this
                        # command before any row is consumed.
                        locked_attempts = self._attempts_bound(
                            command_id=command_id, key=key,
                            command_digest=draft["command_digest"])
                        for locked_attempt in locked_attempts:
                            lstatus, _t, _r = self._derive_attempt(
                                locked_attempt["attempt_id"])
                            if lstatus == "COMMIT_UNKNOWN":
                                raise CmdContractError(
                                    "an attempt under this command "
                                    "is COMMIT_UNKNOWN inside the "
                                    "lock; SS7.11 reconciliation is "
                                    "mandatory and the residue "
                                    "closure must not skip it "
                                    "(SS3.13 step 3)")
                            # Round-7 items 2/4: every terminal
                            # kind is re-checked inside the lock
                            # and every newly seen terminal attempt
                            # is verified before it is consumed --
                            # rounds 1-6 refused COMMIT_UNKNOWN
                            # only and continued past the rest, so
                            # a withdrawal / BLOCKED planted in
                            # the gap closed over the APPLIED
                            # replay.
                            if lstatus in ("SUCCEEDED", "BLOCKED",
                                           "FAILED"):
                                self._verify_terminal_attempt(
                                    locked_attempt, _t,
                                    auditor=auditor)
                            if lstatus == "SUCCEEDED":
                                raise CmdContractError(
                                    "an attempt under this command "
                                    "is SUCCEEDED inside the lock "
                                    "while APPLYING residue remains; "
                                    "residue closure refused "
                                    "(SS3.13 step 3, round-7 "
                                    "item 2)")
                            if lstatus == "BLOCKED":
                                raise CmdContractError(
                                    "an attempt under this command "
                                    "is BLOCKED inside the lock; a "
                                    "BLOCKED terminal coexisting "
                                    "with APPLIED objects must not "
                                    "be masked by the residue "
                                    "closure (SS3.13 step 3, "
                                    "round-7 item 2)")
                            if lstatus == "FAILED":
                                _fev = self._store.fetch_rows(
                                    "failed_attempt_audit_record",
                                    {"attempt_id":
                                     locked_attempt["attempt_id"],
                                     "failure_class":
                                         "EXECUTION_FAILURE",
                                     "rollback_confirmed": True})
                                if not _fev:
                                    raise CmdContractError(
                                        "an attempt under this "
                                        "command is FAILED without "
                                        "rollback evidence inside "
                                        "the lock; residue closure "
                                        "refused (SS3.13 step 3, "
                                        "round-7 item 2)")
                                self._verify_failed_evidence(
                                    _fev, command_id=command_id,
                                    attempt_id=locked_attempt[
                                        "attempt_id"],
                                    auditor=auditor, terminal_row=_t)
                                continue
                            if lstatus != "APPLYING":
                                continue
                            self._result_event(
                                attempt=locked_attempt,
                                result_status="SUCCEEDED",
                                termination_kind="NORMAL_COMPLETION",
                                failure_audit_ref=None,
                                receipt_ref=receipt["receipt_id"],
                                recorded_by=self._attempt_executor_row(
                                    locked_attempt))
                except CmdUniqueViolation:
                    closed_ledger = self._store.fetch_one(
                        "command_ledger",
                        {"execution_idempotency_key": key})
                    closed_receipt = self._store.fetch_one(
                        "applied_command_receipt",
                        {"execution_idempotency_key": key})
                    if closed_ledger is None or closed_receipt is None:
                        raise CmdContractError(
                            "residue closure hit a uniqueness conflict "
                            "and the APPLIED objects no longer resolve; "
                            "consistency violation, fail-closed "
                            "(SS3.13 step 3)")
                    # Round-5 group 6: the conflict exit verifies
                    # the closed pair's identity before replaying
                    # it -- round 4 adopted whatever pair the key
                    # resolved to.
                    if closed_ledger["command_id"] != command_id or \
                            closed_receipt["command_id"] != \
                            command_id or \
                            closed_ledger["approval_ref"] != \
                            approval["approval_id"] or \
                            closed_ledger["command_digest"] != \
                            draft["command_digest"] or \
                            closed_ledger[
                                "environment_binding_digest"] != \
                            self._binding.binding_digest or \
                            closed_receipt["approval_ref"] != \
                            approval["approval_id"] or \
                            closed_receipt[
                                "environment_binding_digest"] != \
                            self._binding.binding_digest or \
                            closed_receipt["command_digest"] != \
                            draft["command_digest"] or \
                            self._store.fetch_rows(
                                "owner_decision_event",
                                {"approval_ref":
                                 approval["approval_id"],
                                 "decision_kind":
                                     "WITHDRAW_BEFORE_EXECUTION"}):
                        raise CmdContractError(
                            "residue closure hit a uniqueness "
                            "conflict and the resolved APPLIED "
                            "objects do not belong to this command; "
                            "consistency violation, fail-closed "
                            "(SS3.13 step 3, round-5 group 6)")
                    # Round-7 items 2/5 (comment 7840228757): the
                    # conflict exit re-checks the ATTEMPT SET and
                    # the command_id-axis withdrawal set before
                    # the replay is allowed to stand -- rounds 1-6
                    # verified only the resolved pair, so an
                    # unclosed residue, a BLOCKED terminal, or an
                    # invisible withdrawal coexisting with the pair
                    # was masked by the conflict-exit replay.
                    for _wev in self._store.fetch_rows(
                            "owner_decision_event",
                            {"command_id": command_id,
                             "decision_kind":
                             "WITHDRAW_BEFORE_EXECUTION"}):
                        if _wev["approval_ref"] != \
                                approval["approval_id"]:
                            raise CmdContractError(
                                "residue closure hit a uniqueness "
                                "conflict and a WITHDRAW decision "
                                "event under this command_id "
                                "carries a different approval_ref; "
                                "consistency violation, fail-closed "
                                "(SS3.13 step 3, round-7 item 5)")
                    # Round-8 item 1: the approval_ref axis is
                    # rescanned on this conflict exit too.
                    self._check_approval_axis(
                        approval=approval, command_id=command_id,
                        key=key,
                        context="on the APPLIED residue closure "
                                "conflict exit")
                    for _att in self._attempts_bound(
                            command_id=command_id, key=key,
                            command_digest=draft["command_digest"]):
                        _st, _t, _r = self._derive_attempt(
                            _att["attempt_id"])
                        if _st in ("APPLYING", "COMMIT_UNKNOWN"):
                            raise CmdContractError(
                                "residue closure hit a uniqueness "
                                "conflict and an attempt remains "
                                f"unclosed ({_st}); consistency "
                                "violation, fail-closed (SS3.13 "
                                "step 3, round-7 item 2)")
                        if _st == "BLOCKED":
                            raise CmdContractError(
                                "residue closure hit a uniqueness "
                                "conflict and a BLOCKED terminal "
                                "coexists with the APPLIED pair; "
                                "consistency violation, fail-closed "
                                "(SS3.13 step 3, round-7 item 2)")
                        if _st in ("SUCCEEDED", "FAILED"):
                            self._verify_terminal_attempt(
                                _att, _t, auditor=auditor)
                        if _st == "FAILED":
                            _fev = self._store.fetch_rows(
                                "failed_attempt_audit_record",
                                {"attempt_id": _att["attempt_id"],
                                 "failure_class": "EXECUTION_FAILURE",
                                 "rollback_confirmed": True})
                            if not _fev:
                                raise CmdContractError(
                                    "residue closure hit a "
                                    "uniqueness conflict and a "
                                    "FAILED attempt carries no "
                                    "rollback evidence; consistency "
                                    "violation, fail-closed "
                                    "(SS3.13 step 3, round-7 "
                                    "item 2)")
                            self._verify_failed_evidence(
                                _fev, command_id=command_id,
                                attempt_id=_att["attempt_id"],
                                auditor=auditor, terminal_row=_t)
                    ledger_row, receipt = closed_ledger, closed_receipt
            return {"state": "APPLIED", "idempotent_replay": True,
                    "ledger": _redacted_replay_row(ledger_row),
                    "receipt": _redacted_replay_row(receipt)}
        if (ledger_row is None) != (receipt is None):
            # Round-2 item 15: exactly one of ledger / receipt exists
            # is a partial-object case for SS7.11 reconciliation;
            # round 1 returned APPLIED on the ledger row alone.
            raise CmdContractError(
                "partial applied objects (CommandLedger XOR "
                "AppliedCommandReceipt); SS7.11 reconciliation is "
                "mandatory and APPLIED must not be replayed (SS3.13 "
                "step 3)")
        withdrawn = self._store.fetch_rows(
            "owner_decision_event",
            {"approval_ref": approval["approval_id"],
             "decision_kind": "WITHDRAW_BEFORE_EXECUTION"})
        if withdrawn:
            if unclosed_cu:
                raise CmdContractError(
                    "a withdrawn command carries an unclosed "
                    "COMMIT_UNKNOWN attempt; SS7.11 reconciliation is "
                    "mandatory and no closure may be written during it "
                    "(SS3.10 / SS3.13 step 3)")
            if residue:
                # SS3.9.2 / SS3.10 withdrawn-residue closure: the
                # failure auditor closes each APPLYING residue with a
                # WITHDRAWN_BEFORE_COMMIT result event under the
                # environment lock; no COMMAND_BLOCKED_TERMINAL event
                # is written for a withdrawn command.
                # Round-4 group 6: the residue set is RE-DERIVED
                # inside the lock from freshly fetched attempts --
                # round 3 closed the lock-free residue list, so an
                # attempt that had closed (or turned COMMIT_UNKNOWN)
                # in the gap was closed a second time and collided
                # on the terminal-result unique index as a raw store
                # error.  A uniqueness collision that still occurs
                # resolves to the WITHDRAWN replay, never a raw
                # error.
                qv = self._store.fetch_one(
                    "queue_version_registration",
                    {"queue_version_id": draft["queue_version_id"]})
                try:
                    with self._store.transaction():
                        self._store.acquire_environment_lock(
                            environment_lock_key(
                                self._binding.binding_digest))
                        # Round-5 group 6: inside the lock the
                        # closure re-verifies its premises -- the
                        # withdrawal event must still exist and no
                        # ledger / receipt may have appeared for
                        # this command.  Round 4 closed residue on
                        # the lock-free withdrawal read alone.
                        locked_withdrawn = self._store.fetch_rows(
                            "owner_decision_event",
                            {"approval_ref": approval["approval_id"],
                             "decision_kind":
                             "WITHDRAW_BEFORE_EXECUTION"})
                        if not locked_withdrawn:
                            raise CmdContractError(
                                "the withdrawal event vanished "
                                "inside the environment lock; "
                                "withdrawn closure refused (SS3.10 / "
                                "SS3.13 step 3, round-5 group 6)")
                        if self._store.fetch_one(
                                "command_ledger",
                                {"execution_idempotency_key":
                                 key}) is not None or \
                                self._store.fetch_one(
                                    "applied_command_receipt",
                                    {"execution_idempotency_key":
                                     key}) is not None:
                            raise CmdContractError(
                                "APPLIED objects appeared inside "
                                "the environment lock for a "
                                "withdrawn command; withdrawn "
                                "closure refused (SS3.10 / SS3.13 "
                                "step 3, round-5 group 6)")
                        # Round-6 group 6: the absence check also
                        # runs on the command_id axis, and the
                        # withdrawal events themselves are
                        # identity-checked inside the lock.
                        if self._store.fetch_one(
                                "command_ledger",
                                {"command_id": command_id}) \
                                is not None or \
                                self._store.fetch_one(
                                    "applied_command_receipt",
                                    {"command_id": command_id}) \
                                is not None:
                            raise CmdContractError(
                                "APPLIED objects registered under "
                                "this command_id appeared inside "
                                "the lock; withdrawn closure refused "
                                "(SS3.10 / SS3.13 step 3, round-6 "
                                "group 6)")
                        # Round-8 item 1: the approval_ref axis
                        # is rescanned inside this lock too.
                        self._check_approval_axis(
                            approval=approval, command_id=command_id,
                            key=key,
                            context="inside the withdrawn closure "
                                    "lock")
                        self._check_withdrawal_events(
                            locked_withdrawn, command_id=command_id)
                        # Round-7 item 5 (comment 7840228757): the
                        # command_id-axis withdrawal scan is synced
                        # into this lock too -- a withdrawal event
                        # planted under this command_id with a
                        # foreign approval_ref is invisible to the
                        # approval-keyed read above.
                        for _wev in self._store.fetch_rows(
                                "owner_decision_event",
                                {"command_id": command_id,
                                 "decision_kind":
                                 "WITHDRAW_BEFORE_EXECUTION"}):
                            if _wev["approval_ref"] != \
                                    approval["approval_id"]:
                                raise CmdContractError(
                                    "a WITHDRAW decision event "
                                    "under this command_id carries "
                                    "a different approval_ref "
                                    "inside the lock; withdrawn "
                                    "closure refused (SS3.10 / "
                                    "SS3.13 step 3, round-7 "
                                    "item 5)")
                        # Round-8 item 2: the attempt set is
                        # fetched on both axes and bound to this
                        # command before any row is consumed.
                        locked_attempts = self._attempts_bound(
                            command_id=command_id, key=key,
                            command_digest=draft["command_digest"])
                        for locked_attempt in locked_attempts:
                            lstatus, _t, _r = self._derive_attempt(
                                locked_attempt["attempt_id"])
                            if lstatus == "COMMIT_UNKNOWN":
                                raise CmdContractError(
                                    "a withdrawn command carries an "
                                    "unclosed COMMIT_UNKNOWN attempt "
                                    "inside the lock; SS7.11 "
                                    "reconciliation is mandatory "
                                    "(SS3.10 / SS3.13 step 3)")
                            # Round-7 item 4: a terminal attempt
                            # first seen inside the lock is
                            # verified (identity / binding /
                            # pairing) and FAILED evidence is
                            # fully verified before either is
                            # consumed -- rounds 1-6 checked only
                            # the derived kind / existence here.
                            if lstatus in ("SUCCEEDED", "BLOCKED",
                                           "FAILED"):
                                self._verify_terminal_attempt(
                                    locked_attempt, _t,
                                    auditor=auditor)
                            # Round-6 group 6: the in-lock scan
                            # re-checks the terminal KIND of every
                            # already-closed attempt -- a SUCCEEDED
                            # attempt, a BLOCKED attempt not closed
                            # as WITHDRAWN_BEFORE_COMMIT, or a
                            # FAILED attempt without rollback
                            # evidence must not be masked by the
                            # withdrawn closure.
                            if lstatus == "SUCCEEDED":
                                raise CmdContractError(
                                    "a withdrawn command carries a "
                                    "SUCCEEDED attempt inside the "
                                    "lock; withdrawn closure refused "
                                    "(SS3.10 / SS3.13 step 3, "
                                    "round-6 group 6)")
                            if lstatus == "BLOCKED" and \
                                    (_t or {}).get(
                                        "attempt_termination_kind") != \
                                    "WITHDRAWN_BEFORE_COMMIT":
                                raise CmdContractError(
                                    "a withdrawn command carries a "
                                    "BLOCKED attempt whose "
                                    "termination is not "
                                    "WITHDRAWN_BEFORE_COMMIT inside "
                                    "the lock; withdrawn closure "
                                    "refused (SS3.10 / SS3.13 "
                                    "step 3, round-6 group 6)")
                            if lstatus == "FAILED":
                                _fev = self._store.fetch_rows(
                                    "failed_attempt_audit_record",
                                    {"attempt_id":
                                     locked_attempt["attempt_id"],
                                     "failure_class":
                                         "EXECUTION_FAILURE",
                                     "rollback_confirmed": True})
                                if not _fev:
                                    raise CmdContractError(
                                        "a withdrawn command "
                                        "carries a FAILED attempt "
                                        "without rollback evidence "
                                        "inside the lock; withdrawn "
                                        "closure refused (SS3.10 / "
                                        "SS3.13 step 3, round-6 "
                                        "group 6)")
                                # Round-7 item 4: the evidence is
                                # fully verified, not just present.
                                self._verify_failed_evidence(
                                    _fev, command_id=command_id,
                                    attempt_id=locked_attempt[
                                        "attempt_id"],
                                    auditor=auditor, terminal_row=_t)
                            if lstatus != "APPLYING":
                                continue
                            audit = self._failed_audit(
                                command_id=command_id,
                                attempt_id=locked_attempt["attempt_id"],
                                attempt_kind="COMMAND_ATTEMPT",
                                failure_class="EXECUTION_FAILURE",
                                failure_code=(
                                    "WITHDRAWN_BEFORE_COMMIT_RECONCILED"),
                                failure_outcome="BLOCKED",
                                failure_detail_ref=(
                                    "SS3.10:withdrawn-residue"),
                                principal=auditor,
                                rollback_confirmed=True)
                            self._result_event(
                                attempt=locked_attempt,
                                result_status="BLOCKED",
                                termination_kind=(
                                    "WITHDRAWN_BEFORE_COMMIT"),
                                failure_audit_ref=audit["failed_audit_id"],
                                receipt_ref=None, recorded_by=auditor)
                except CmdUniqueViolation:
                    # Round-5 group 6: a uniqueness collision no
                    # longer resolves to the WITHDRAWN replay bare.
                    # The post-conflict state is re-verified -- the
                    # withdrawal event must still exist, no ledger /
                    # receipt may exist for this command, and every
                    # attempt must be closed (none APPLYING or
                    # COMMIT_UNKNOWN) -- before the replay below is
                    # allowed to stand.
                    _still_withdrawn = self._store.fetch_rows(
                        "owner_decision_event",
                        {"approval_ref": approval["approval_id"],
                         "decision_kind": "WITHDRAW_BEFORE_EXECUTION"})
                    # Round-7 item 5: the command_id axis is
                    # re-checked on this exit too -- an invisible
                    # withdrawal (foreign approval_ref under this
                    # command_id) must not let the replay stand.
                    _cmd_axis_clean = all(
                        _wev["approval_ref"] ==
                        approval["approval_id"]
                        for _wev in self._store.fetch_rows(
                            "owner_decision_event",
                            {"command_id": command_id,
                             "decision_kind":
                             "WITHDRAW_BEFORE_EXECUTION"}))
                    _no_applied = self._store.fetch_one(
                        "command_ledger",
                        {"execution_idempotency_key": key}) is None and \
                        self._store.fetch_one(
                            "applied_command_receipt",
                            {"execution_idempotency_key":
                             key}) is None and \
                        self._store.fetch_one(
                            "command_ledger",
                            {"command_id": command_id}) is None and \
                        self._store.fetch_one(
                            "applied_command_receipt",
                            {"command_id": command_id}) is None and \
                        self._store.fetch_one(
                            "command_ledger",
                            {"approval_ref":
                             approval["approval_id"]}) is None and \
                        self._store.fetch_one(
                            "applied_command_receipt",
                            {"approval_ref":
                             approval["approval_id"]}) is None
                    _all_closed = True
                    for _att in self._attempts_bound(
                            command_id=command_id, key=key,
                            command_digest=draft["command_digest"]):
                        _st, _t, _r = self._derive_attempt(
                            _att["attempt_id"])
                        if _st in ("APPLYING", "COMMIT_UNKNOWN"):
                            _all_closed = False
                        elif _st == "SUCCEEDED":
                            _all_closed = False
                        elif _st == "BLOCKED" and \
                                (_t or {}).get(
                                    "attempt_termination_kind") != \
                                "WITHDRAWN_BEFORE_COMMIT":
                            _all_closed = False
                        elif _st == "FAILED" and not \
                                self._store.fetch_rows(
                                    "failed_attempt_audit_record",
                                    {"attempt_id": _att["attempt_id"],
                                     "failure_class":
                                         "EXECUTION_FAILURE",
                                     "rollback_confirmed": True}):
                            _all_closed = False
                        # Round-7 item 4: terminal attempts on
                        # this exit are verified before the replay
                        # is allowed to stand.
                        if _st in ("SUCCEEDED", "BLOCKED", "FAILED"):
                            self._verify_terminal_attempt(
                                _att, _t, auditor=auditor)
                        if _st == "FAILED":
                            # Round-8 item 3 (comment 7857299069):
                            # the FAILED evidence is verified IN
                            # FULL on this exit (binding /
                            # environment / attempt_kind /
                            # failure_outcome / role-pinned
                            # principal / audit_digest recompute /
                            # terminal binding) -- rounds 1-7
                            # checked only the evidence principal
                            # here, so a forged evidence row whose
                            # principal happened to verify (but
                            # whose command / environment /
                            # audit_digest did not) could be
                            # consumed by the WITHDRAWN replay.
                            _fev = self._store.fetch_rows(
                                "failed_attempt_audit_record",
                                {"attempt_id": _att["attempt_id"],
                                 "failure_class": "EXECUTION_FAILURE",
                                 "rollback_confirmed": True})
                            if _fev:
                                self._verify_failed_evidence(
                                    _fev, command_id=command_id,
                                    attempt_id=_att["attempt_id"],
                                    auditor=auditor,
                                    terminal_row=_t)
                    if _still_withdrawn and _no_applied and \
                            _all_closed and _cmd_axis_clean:
                        self._check_withdrawal_events(
                            _still_withdrawn, command_id=command_id)
                    if not (_still_withdrawn and _no_applied
                            and _all_closed and _cmd_axis_clean):
                        raise CmdContractError(
                            "withdrawn closure hit a uniqueness "
                            "conflict and the post-conflict state "
                            "does not verify as a closed withdrawn "
                            "command; consistency violation, "
                            "fail-closed (SS3.13 step 3, round-5 "
                            "group 6)")
            return {"state": "WITHDRAWN", "idempotent_replay": True,
                    "decision_event": _redacted_replay_row(
                        withdrawn[-1])}
        if approval["approval_decision"] == "NOT_APPROVED":
            if residue or unclosed_cu:
                raise CmdContractError(
                    "a NOT_APPROVED command carries attempt residue; "
                    "consistency violation, fail-closed (SS3.13 step 3)")
            return {"state": "NOT_APPROVED", "idempotent_replay": True,
                    "approval": _redacted_replay_row(approval)}
        if unclosed_cu:
            raise CmdContractError(
                "an unclosed COMMIT_UNKNOWN attempt exists; SS7.11 "
                "reconciliation is mandatory and no new attempt may "
                "start (SS3.13 step 3)")
        if residue:
            raise CmdContractError(
                "an APPLYING attempt residue exists with no result "
                "event; SS7.11 reconciliation is mandatory and no "
                "new attempt may start (SS3.13 step 3)")
        # The consistency scan itself moved BEFORE the replay
        # branches (round-4 group 6); what remains here is the
        # terminal-replay selection over the same full derivation:
        # a FAILED attempt with rollback evidence marks the command
        # retryable, and the first BLOCKED terminal row (in the
        # deterministic derivation order) is the replay object.
        retry_allowed = False
        blocked_replay = None
        for attempt, status, terminal_row in derived:
            if status == "FAILED":
                retry_allowed = True
            if status == "BLOCKED" and blocked_replay is None:
                blocked_replay = terminal_row
        if blocked_replay is not None:
            return {"state": "BLOCKED", "idempotent_replay": True,
                    "result": _redacted_replay_row(blocked_replay)}
        # Step 4: queue-state re-check (new-write path only).
        state, _ = self.derive_queue_state(draft["queue_version_id"])
        if state != "OWNER_APPROVED":
            raise CmdContractError(
                f"execution requires queue state OWNER_APPROVED, got "
                f"{state} (SS4.5 step 4)")
        if approval["review_mode"] == "ANALYST_REVIEWED":
            bound = self._bound_review_ref(draft["queue_version_id"])
            if bound is None or approval["review_ref"] != bound or \
                    draft["payload"]["review_ref"] != bound:
                raise CmdContractError(
                    "review_ref does not exactly equal the unique bound "
                    "review_id (SS4.5 step 4 / SS3.6)")
        else:
            if approval["review_ref"] is not None or \
                    draft["payload"]["review_ref"] is not None:
                raise CmdContractError(
                    "OWNER_DIRECT_RULING execution requires review_ref "
                    "None on draft and approval (SS4.5 step 4)")
            # Round-2 item 17: the OWNER_DIRECT branch must ALSO
            # re-check that no analyst review event is bound to this
            # queue version; round 1 checked only the review_ref fields
            # (approve's direct branch had the event check, execute's
            # did not).
            review_events = self._store.fetch_rows(
                "queue_version_event",
                {"queue_version_id": draft["queue_version_id"]})
            if any(e["event_kind"] in ("ANALYST_CONFIRMED",
                                       "ANALYST_REJECTED")
                   for e in review_events):
                raise CmdContractError(
                    "OWNER_DIRECT_RULING execution requires no bound "
                    "review event on the queue version (SS4.5 step 4 / "
                    "SS10.7.1)")
        # Step 5: digest equality, then the CAS stage.
        if approval["command_digest"] != draft["command_digest"]:
            return self._deterministic_rejection(
                draft=draft, approval=approval, executor=executor,
                auditor=auditor, failure_code="DIGEST_MISMATCH",
                detail_ref="SS3.13:approval-digest-differs-from-draft")
        outcome = self._cas_stage(
            draft=draft, approval=approval, executor=executor,
            auditor=auditor, builder=builder)
        if outcome.get("state") == "APPLIED":
            # Contract AC-06 / SS7.10: the dual-shape post-commit
            # readback record is produced AFTER the main transaction
            # commits, by re-reading the persisted sections.
            outcome["readback_records"] = \
                self._produce_post_commit_readback(outcome)
        return outcome

    # -- slice 2: initialization baselines + AC-06 readback ------------

    def register_initialization_baselines(
            self, *, actor: dict, run_scope: str, trade_date: str,
            initialization_manifest_id: str,
            domain_specs: dict, ledger_as_of=None) -> list:
        """SS2.14 / SS6.1 initialization baselines for the seven
        formal domains (slice-2 fix round item 5).  Formal-
        environment initialization stays BLOCKED inside the
        write-set registrar and has no entry here."""
        if self._binding.environment_kind == "FORMAL":
            # SS6.1: the formal-environment gate is an environment
            # gate -- it fires before any actor verification, so a
            # FORMAL binding is refused outright whoever calls.
            raise CmdContractError(
                "SS6.1:formal-environment initialization is BLOCKED "
                "until the formal first order is separately approved; "
                "no baseline may be written for a FORMAL binding")
        actor = self._verify(actor, "CMD_DRAFT_BUILDER")
        from engines.cmd_engine.write_set import (
            register_initialization_baselines as _register_baselines)
        return _register_baselines(
            self, actor=actor, run_scope=run_scope,
            trade_date=trade_date,
            initialization_manifest_id=initialization_manifest_id,
            domain_specs=domain_specs, ledger_as_of=ledger_as_of)

    def _produce_post_commit_readback(self, outcome: dict) -> list:
        from engines.cmd_engine.write_set import (
            produce_readback_records)
        return produce_readback_records(self, outcome=outcome)

    def _check_approval_axis(self, *, approval: dict, command_id: str,
                             key: str, context: str) -> None:
        """Round-8 item 1 (comment 7857299069): the approval_ref-axis
        ledger / receipt scan, shared by the five fallback legs.
        The step-3 pre-scan (round-7 supplement item 1) scans this
        axis lock-free; the APPLIED lock interior and its conflict
        exit, the withdrawn lock interior and its conflict exit,
        and the decisive recheck previously rescanned only the key
        and command_id axes, so an APPLIED object planted with
        approval_ref = THIS approval and a foreign command_id / key
        was invisible inside those legs and could be masked by a
        close-out / replay or coexist with a CAS finalisation."""
        for _obj_name, _obj_table in (
                ("command_ledger", "command_ledger"),
                ("applied_command_receipt",
                 "applied_command_receipt")):
            for _obj in self._store.fetch_rows(
                    _obj_table,
                    {"approval_ref": approval["approval_id"]}):
                if _obj["command_id"] != command_id or \
                        _obj["execution_idempotency_key"] != key:
                    raise CmdContractError(
                        f"a {_obj_name} row registered under this "
                        "approval_ref names a different command_id "
                        "or carries a different execution key "
                        f"({context}); a dual-terminal state must "
                        "not be masked, consistency violation, "
                        "fail-closed (SS3.13 step 3, round-8 "
                        "item 1)")

    def _attempts_bound(self, *, command_id: str, key: str,
                        command_digest: str) -> list:
        """Round-8 item 2 (comment 7857299069): the attempt set for
        a lock / conflict leg, fetched on the command_id AND
        execution-key axes (deduplicated by attempt_id, in the
        deterministic derivation order) with every row bound to
        this command before it is consumed -- command_id, key,
        environment and command_digest must all name THIS command.
        The legs previously fetched by command_id alone, so a
        key-axis attempt naming a foreign command was invisible,
        and a newly seen terminal was consumed without binding: a
        planted APPLYING attempt carrying this command_id with a
        foreign key / environment could be closed to a terminal by
        a close-out, and a foreign-command FAILED attempt could
        serve as the retryable predecessor in the decisive
        recheck."""
        seen = {}
        for crit in ({"command_id": command_id},
                     {"execution_idempotency_key": key}):
            for att in self._store.fetch_rows("command_attempt", crit):
                seen[att["attempt_id"]] = att
        attempts = sorted(
            seen.values(),
            key=lambda a: (a["attempt_started_at"], a["attempt_id"]))
        for att in attempts:
            if att["command_id"] != command_id or \
                    att["execution_idempotency_key"] != key or \
                    att["environment_binding_digest"] != \
                    self._binding.binding_digest or \
                    att["command_digest"] != command_digest:
                raise CmdContractError(
                    "an attempt in the command_id / execution-key "
                    "axis set does not bind to this command "
                    "(command_id / execution key / environment / "
                    "command_digest mismatch: "
                    f"{att['attempt_id']}); foreign-object "
                    "refusal, the leg must not consume it "
                    "(SS3.13 step 3, round-8 item 2)")
        return attempts

    def _recheck_decisive_state_in_lock(self, *, draft: dict,
                                        approval: dict,
                                        auditor) -> None:
        """Round-3 item 18: decisive-state re-verification INSIDE the
        environment lock, immediately before an attempt is registered
        on a finalisation path.  The step-3 / step-4 checks in
        execute() run lock-free, so a withdrawal (or a concurrent
        execute) landing between those checks and the locked stage
        could finalise an already-withdrawn command or register a
        second attempt under the same execution key and surface a raw
        uniqueness error.  Inside the lock the queue state must still
        be OWNER_APPROVED, the approval must carry no
        WITHDRAW_BEFORE_EXECUTION decision, and no attempt under this
        execution key may stand in a state step 3 reserves for replay
        or reconciliation (a FAILED attempt with rollback evidence is
        the one retryable predecessor); any drift aborts the stage
        with a contract error (the transaction rolls back, nothing is
        finalised)."""
        state, _ = self.derive_queue_state(draft["queue_version_id"])
        if state != "OWNER_APPROVED":
            raise CmdContractError(
                f"queue state inside the environment lock is {state}, "
                "not OWNER_APPROVED; the command's decisive state "
                "changed after the lock-free checks and finalisation "
                "is refused (SS3.10 / SS4.5)")
        # Round-4 group 6: the approval record is RE-READ inside the
        # lock and its decisive fields (decision, command digest,
        # approved item, review binding) must still equal the values
        # the lock-free path checked; and the ledger / receipt tables
        # are re-scanned under this execution key -- an APPLIED
        # object pair appearing in the gap means step 3 owns the
        # command, not this finalisation path.  Round 3 re-checked
        # only the queue state, the withdrawal events and the prior
        # attempts.
        fresh_approval = self._store.fetch_one(
            "owner_approval_record",
            {"approval_id": approval["approval_id"]})
        if fresh_approval is None:
            raise CmdContractError(
                "the approval record vanished inside the "
                "environment lock; finalisation refused (SS3.3)")
        # Round-5 group 6: the re-read approval's command_id and
        # environment are compared too -- round 4 compared only the
        # six decisive content fields, so an approval row re-pointed
        # at another command inside the gap passed the recheck.
        if fresh_approval["command_id"] != approval["command_id"] or \
                fresh_approval["environment_binding_digest"] != \
                self._binding.binding_digest:
            raise CmdContractError(
                "approval command_id / environment changed inside "
                "the environment lock; finalisation refused "
                "(SS3.3, round-5 group 6)")
        for field in ("approval_decision", "command_digest",
                      "approved_command_item_id", "review_ref",
                      "review_digest", "review_mode"):
            if fresh_approval[field] != approval[field]:
                raise CmdContractError(
                    f"approval {field} changed inside the "
                    "environment lock "
                    f"({approval[field]!r} -> "
                    f"{fresh_approval[field]!r}); finalisation "
                    "refused (SS3.3, round-4 group 6)")
        _key = execution_idempotency_key(
            approval["approval_id"],
            approval["approved_command_item_id"])
        if self._store.fetch_one(
                "command_ledger",
                {"execution_idempotency_key": _key}) is not None or \
                self._store.fetch_one(
                    "applied_command_receipt",
                    {"execution_idempotency_key": _key}) is not None:
            raise CmdContractError(
                "APPLIED objects appeared under this execution key "
                "inside the environment lock; SS3.13 step 3 owns "
                "the command and no finalisation may proceed "
                "(SS3.13)")
        # Round-5 group 6: the rescan is by command_id as well as by
        # execution key -- round 4 scanned ledger / receipt /
        # attempts by key only, so an object registered under this
        # command_id with a DIFFERENT key was invisible inside the
        # lock.
        if self._store.fetch_rows(
                "command_ledger",
                {"command_id": draft["command_id"]}) or \
                self._store.fetch_rows(
                    "applied_command_receipt",
                    {"command_id": draft["command_id"]}):
            raise CmdContractError(
                "APPLIED objects are registered under this "
                "command_id inside the environment lock; SS3.13 "
                "step 3 owns the command and no finalisation may "
                "proceed (SS3.13, round-5 group 6)")
        # Round-8 item 1: the approval_ref axis is rescanned in
        # the decisive recheck too (the leg previously rescanned
        # the key and command_id axes only).
        self._check_approval_axis(
            approval=approval, command_id=draft["command_id"],
            key=_key, context="inside the decisive recheck")
        withdrawn = self._store.fetch_rows(
            "owner_decision_event",
            {"approval_ref": approval["approval_id"],
             "decision_kind": "WITHDRAW_BEFORE_EXECUTION"})
        if withdrawn:
            raise CmdContractError(
                "the approval was withdrawn before this locked stage "
                "ran; a withdrawn command is never finalised by the "
                "execution path (SS3.10)")
        # Round-7 item 5 (comment 7840228757): the command_id-axis
        # withdrawal scan is synced into the decisive recheck -- a
        # withdrawal event planted under this command_id with a
        # foreign approval_ref is invisible to the approval-keyed
        # read above and must not let a finalisation proceed.
        for _wev in self._store.fetch_rows(
                "owner_decision_event",
                {"command_id": draft["command_id"],
                 "decision_kind": "WITHDRAW_BEFORE_EXECUTION"}):
            if _wev["approval_ref"] != approval["approval_id"]:
                raise CmdContractError(
                    "a WITHDRAW decision event under this "
                    "command_id carries a different approval_ref "
                    "inside the lock; finalisation refused "
                    "(SS3.10 / SS3.13, round-7 item 5)")
        key = execution_idempotency_key(
            approval["approval_id"], approval["approved_command_item_id"])
        # Round-5 group 6: attempts are rescanned by command_id as
        # well as by execution key (deduplicated by attempt_id).
        # Round-8 item 2: the rescan goes through _attempts_bound,
        # so every rescanned row is also bound to this command
        # (command_id / key / environment / command_digest) before
        # it is consumed -- a foreign-command FAILED attempt can no
        # longer serve as the retryable predecessor below.
        for prior_attempt in self._attempts_bound(
                command_id=draft["command_id"], key=key,
                command_digest=draft["command_digest"]):
            prior_status, _t, _r = self._derive_attempt(
                prior_attempt["attempt_id"])
            # Round-7 item 4: a terminal attempt first seen inside
            # this lock is verified, and a FAILED predecessor's
            # evidence is fully verified, before either is
            # consumed -- rounds 1-6 checked only the derived
            # status / evidence existence here.
            if prior_status in ("SUCCEEDED", "BLOCKED", "FAILED"):
                self._verify_terminal_attempt(
                    prior_attempt, _t, auditor=auditor)
            if prior_status == "FAILED":
                evidence = self._store.fetch_rows(
                    "failed_attempt_audit_record",
                    {"attempt_id": prior_attempt["attempt_id"],
                     "failure_class": "EXECUTION_FAILURE",
                     "rollback_confirmed": True})
                if evidence:
                    self._verify_failed_evidence(
                        evidence, command_id=draft["command_id"],
                        attempt_id=prior_attempt["attempt_id"],
                        auditor=auditor, terminal_row=_t)
                    # The one legitimate predecessor: a FAILED
                    # attempt with rollback evidence, after which
                    # SS3.13 step 3 allows a fresh attempt.
                    continue
            raise CmdContractError(
                "an attempt is already registered under this "
                "execution key in state "
                f"{prior_status}; SS3.13 step-3 replay rules govern "
                "it and no second attempt may be registered (SS3.13)")

    def _cas_stage(self, *, draft: dict, approval: dict, executor: dict,
                   auditor: dict, builder: dict) -> dict:
        """SS5.3 CAS stage as ONE environment-lock transaction (S4;
        round-2 items 18/20).

        Inside a single locked transaction: parent-aware known-prior
        verification, the environment-filtered ledger scan, the CAS
        predicate, and -- on conflict -- attempt registration, the
        auditor finalisation trio and the generation g+1 requeue with
        its sibling-diagnosed first event.  Round 1 ran the predicate
        lock-free over an unfiltered ledger scan, registered the
        attempt outside any transaction, and requeued in a third
        transaction; a crash between the pieces left torn state.
        """
        command_kind = draft["command_kind"]
        payload = draft["payload"]
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        with self._store.transaction():
            self._store.acquire_environment_lock(
                environment_lock_key(self._binding.binding_digest))
            # Round-3 item 18: decisive state is re-verified inside
            # the lock before anything is finalised (see
            # _recheck_decisive_state_in_lock).
            self._recheck_decisive_state_in_lock(
                draft=draft, approval=approval, auditor=auditor)
            if payload.get("parent_ledger_as_of") is None:
                # Round-5 ruling 2 (comment 7838017353): a MISSING
                # parent_ledger_as_of is a deterministic guard
                # violation, not a recoverable admission case --
                # SS3.1 fixes the field non-nullable and SS3.9.3's
                # recoverable list does not cover it.  It receives
                # the same audited terminal finalisation as an
                # INVALID parent (attempt + EXECUTION_FAILURE audit
                # + BLOCKED + COMMAND_BLOCKED_TERMINAL, inside this
                # locked transaction), under the distinguishing
                # failure_code PARENT_LEDGER_AS_OF_MISSING.  Round
                # 4's ADMISSION_REJECTION disposition (audit outside
                # the transaction, no terminal burn, withdrawal
                # left possible) is superseded by the ruling;
                # registration now refuses parent=None at the entry
                # as well, so this branch is the backstop for rows
                # planted past register_draft.
                attempt = self._register_attempt(
                    draft=draft, approval=approval, executor=executor)
                outcome = self._finalise_blocked_in_tx(
                    draft=draft, attempt=attempt, auditor=auditor,
                    failure_code="PARENT_LEDGER_AS_OF_MISSING",
                    detail_ref="SS5.3:parent-ledger-as-of-missing")
                outcome["failure_code"] = "PARENT_LEDGER_AS_OF_MISSING"
                return outcome
            parent_as_of_raw = payload.get("parent_ledger_as_of")
            from datetime import datetime as _dt
            parent_as_of = None
            if isinstance(parent_as_of_raw, _dt):
                parent_as_of = parent_as_of_raw
            elif isinstance(parent_as_of_raw, str):
                try:
                    parent_as_of = _dt.fromisoformat(parent_as_of_raw)
                except ValueError:
                    parent_as_of = None
            if parent_as_of is None or \
                    parent_as_of.tzinfo is None or \
                    parent_as_of.utcoffset() is None:
                # Round-3 item 18: an unparseable, wrongly-typed or
                # timezone-naive parent_ledger_as_of used to escape
                # execute() as a bare TypeError / ValueError with no
                # audited terminal state.  It now receives the same
                # deterministic-rejection finalisation as every other
                # SS5.3 input failure: attempt + failure audit +
                # BLOCKED result + COMMAND_BLOCKED_TERMINAL, inside
                # this locked transaction (no requeue -- requeue is
                # reserved for CAS_CONFLICT, SS10.6).
                attempt = self._register_attempt(
                    draft=draft, approval=approval, executor=executor)
                outcome = self._finalise_blocked_in_tx(
                    draft=draft, attempt=attempt, auditor=auditor,
                    failure_code="INVALID_PARENT_LEDGER_AS_OF",
                    detail_ref="SS5.3:parent-ledger-as-of-invalid")
                outcome["failure_code"] = "INVALID_PARENT_LEDGER_AS_OF"
                return outcome
            # Round-5 group 6/8 backstop: a malformed
            # known_prior_command_refs shape (a plain string about
            # to be iterated character by character, a non-str
            # element) or a prior row whose cmd_applied_at is not a
            # timezone-aware datetime receives the same audited
            # KNOWN_PRIOR_VIOLATION finalisation -- register_draft
            # shape-checks the refs at the entry, so this branch is
            # the backstop for rows planted past it, and the
            # applied-at comparison below can no longer escape as a
            # bare TypeError.
            _kp_refs = payload.get("known_prior_command_refs")
            _kp_violation = None
            _kp_ref = None
            if isinstance(_kp_refs, str) or \
                    not isinstance(_kp_refs, (list, tuple)):
                _kp_violation = "malformed-refs-shape"
            else:
                for _r in _kp_refs:
                    if not isinstance(_r, str) or not _r:
                        _kp_violation = "malformed-refs-shape"
                        _kp_ref = _r
                        break
                if _kp_violation is None:
                    for _r in _kp_refs:
                        _row = self._store.fetch_one(
                            "command_ledger", {"command_id": _r})
                        if _row is None:
                            continue
                        _applied_at = _row["cmd_applied_at"]
                        if not isinstance(_applied_at, _dt) or \
                                _applied_at.tzinfo is None or \
                                _applied_at.utcoffset() is None:
                            _kp_violation = "untyped-applied-at"
                            _kp_ref = _r
                            break
            if _kp_violation is not None:
                attempt = self._register_attempt(
                    draft=draft, approval=approval, executor=executor)
                outcome = self._finalise_blocked_in_tx(
                    draft=draft, attempt=attempt, auditor=auditor,
                    failure_code="KNOWN_PRIOR_VIOLATION",
                    detail_ref=(
                        f"SS5.3:known-prior:{_kp_violation}:"
                        f"{_kp_ref}"))
                outcome["failure_code"] = "KNOWN_PRIOR_VIOLATION"
                return outcome
            for prior_ref in payload.get("known_prior_command_refs") or ():
                # Round-4 group 6: a known-prior violation (missing
                # ledger row, foreign environment, or an application
                # time after the parent) receives the audited
                # deterministic-rejection finalisation with failure
                # code KNOWN_PRIOR_VIOLATION and a detail_ref naming
                # the sub-case; round 3 raised a bare CmdContractError
                # inside the transaction, which rolled back and left
                # no attempt, no audit and no terminal state.
                prior_row = self._store.fetch_one(
                    "command_ledger", {"command_id": prior_ref})
                violation = None
                if prior_row is None:
                    violation = "missing-ledger-row"
                elif prior_row["environment_binding_digest"] != \
                        self._binding.binding_digest:
                    violation = "foreign-environment"
                elif prior_row["cmd_applied_at"] > parent_as_of:
                    violation = "applied-after-parent"
                if violation is not None:
                    attempt = self._register_attempt(
                        draft=draft, approval=approval,
                        executor=executor)
                    outcome = self._finalise_blocked_in_tx(
                        draft=draft, attempt=attempt, auditor=auditor,
                        failure_code="KNOWN_PRIOR_VIOLATION",
                        detail_ref=(
                            f"SS5.3:known-prior:{violation}:"
                            f"{prior_ref}"))
                    outcome["failure_code"] = "KNOWN_PRIOR_VIOLATION"
                    return outcome
            # Round-6 group 6/8: prior_applied_dependency_refs
            # receives the same shape backstop as
            # known_prior_command_refs above -- round 5
            # shape-checked only the known-prior refs at this
            # stage, so a malformed prior-applied shape (a plain
            # string, a non-str element) planted past
            # register_draft escaped the CAS stage unchecked.
            _pa_refs = payload.get("prior_applied_dependency_refs")
            if isinstance(_pa_refs, str) or \
                    not isinstance(_pa_refs, (list, tuple)) or \
                    any(not isinstance(_r, str) or not _r
                        for _r in _pa_refs):
                attempt = self._register_attempt(
                    draft=draft, approval=approval, executor=executor)
                outcome = self._finalise_blocked_in_tx(
                    draft=draft, attempt=attempt, auditor=auditor,
                    failure_code="KNOWN_PRIOR_VIOLATION",
                    detail_ref="SS5.3:prior-applied:"
                               "malformed-refs-shape")
                outcome["failure_code"] = "KNOWN_PRIOR_VIOLATION"
                return outcome
            # Round-11 Major 1 (Codex audit round 1, PR #21 comment
            # 7858920024): SS3.1 line 1690 fixes the validation
            # guard of prior_applied_dependency_refs as "before
            # execution, any ref not APPLIED is BLOCKED" -- the
            # refs are RESOLVED here, inside the lock, before the
            # CAS predicate, not merely shape-checked.  A dependency
            # is APPLIED only when this environment's ledger holds
            # its row AND an applied receipt binds the same command
            # in this environment (the same pair the SS3.13 replay
            # side requires).  A missing row (never applied, still
            # in flight, or closed by another terminal), a
            # foreign-environment row, or a row without its receipt
            # receives the audited deterministic-rejection trio
            # under DEPENDENCY_NOT_APPLIED; rounds 5-10 let such a
            # command fall through to the bare no-executor refusal
            # or a misclassified CAS_CONFLICT.
            for _dep_ref in _pa_refs:
                _dep_row = self._store.fetch_one(
                    "command_ledger", {"command_id": _dep_ref})
                _dep_violation = None
                if _dep_row is None:
                    _dep_violation = "missing-ledger-row"
                elif _dep_row["environment_binding_digest"] != \
                        self._binding.binding_digest:
                    _dep_violation = "foreign-environment"
                else:
                    _dep_receipt = self._store.fetch_one(
                        "applied_command_receipt",
                        {"command_id": _dep_ref})
                    if _dep_receipt is None:
                        _dep_violation = "missing-applied-receipt"
                    elif _dep_receipt[
                            "environment_binding_digest"] != \
                            self._binding.binding_digest:
                        _dep_violation = "foreign-environment"
                if _dep_violation is not None:
                    attempt = self._register_attempt(
                        draft=draft, approval=approval,
                        executor=executor)
                    outcome = self._finalise_blocked_in_tx(
                        draft=draft, attempt=attempt, auditor=auditor,
                        failure_code="DEPENDENCY_NOT_APPLIED",
                        detail_ref=(
                            f"SS3.1:prior-applied-dependency:"
                            f"{_dep_violation}:{_dep_ref}"))
                    outcome["failure_code"] = \
                        "DEPENDENCY_NOT_APPLIED"
                    return outcome
            affected = tuple(payload["affected_domains"])
            conflict_domains = derive_conflict_domains(
                command_kind, affected)
            ledger_rows = self._store.fetch_rows(
                "command_ledger",
                {"environment_binding_digest":
                 self._binding.binding_digest})
            shaped = [{
                "conflict_domains": list(r["conflict_domains"] or []),
                "cmd_applied_at": r["cmd_applied_at"],
            } for r in ledger_rows]
            if not has_newer_conflicting_command(
                    shaped, conflict_domains=conflict_domains,
                    parent_ledger_as_of=parent_as_of):
                # Slice 2 (issue #15 dispatch 7859533600): the
                # four-domain write-set stage.  Deterministic guard
                # rejections (Slice2Blocked, raised by the planners
                # BEFORE any write) receive the same audited
                # finalisation trio as every other SS5.3 rejection;
                # a successful plan commits its whole write set in
                # this transaction.
                from engines.cmd_engine.write_set import (
                    Slice2Blocked, apply_write_set)
                try:
                    return apply_write_set(
                        self, draft=draft, approval=approval,
                        executor=executor)
                except Slice2Blocked as blocked:
                    attempt = self._register_attempt(
                        draft=draft, approval=approval,
                        executor=executor)
                    outcome = self._finalise_blocked_in_tx(
                        draft=draft, attempt=attempt, auditor=auditor,
                        failure_code=blocked.failure_code,
                        detail_ref=blocked.detail_ref)
                    outcome["failure_code"] = blocked.failure_code
                    return outcome
            attempt = self._register_attempt(
                draft=draft, approval=approval, executor=executor)
            outcome = self._finalise_blocked_in_tx(
                draft=draft, attempt=attempt, auditor=auditor,
                failure_code="CAS_CONFLICT",
                detail_ref="SS5.3:IsCasConflict")
            # SS10.6: only a CAS-conflict COMMAND_BLOCKED_TERMINAL
            # ending may open generation g+1, created by
            # CMD_DRAFT_BUILDER, with zero inheritance of review /
            # draft / approval.  Round-2 item 9: the new generation's
            # first event is judged by the same sibling diagnosis as
            # an initial enqueue (excluding the just-blocked original
            # generation), not hard-wired to ENQUEUED_PENDING.
            diagnostics = self._sibling_diagnostics(
                qv["theme_id"],
                exclude_queue_version_id=qv["queue_version_id"])
            primary = primary_held_diagnostic(diagnostics)
            new_qv_id = _uid("qver")
            self._store.insert_row("queue_version_registration", {
                "queue_version_id": new_qv_id,
                "theme_id": qv["theme_id"],
                "environment_binding_digest": self._binding.binding_digest,
                "proposal_ref": qv["proposal_ref"],
                "proposal_version": qv["proposal_version"],
                "proposal_digest": qv["proposal_digest"],
                "subject_key_digest": qv["subject_key_digest"],
                "queue_generation": int(qv["queue_generation"]) + 1,
                "prior_queue_version_id": qv["queue_version_id"],
                "requeue_reason": "CAS_CONFLICT_REQUEUE",
                "registered_at": _now(),
            })
            if primary is not None:
                self._queue_event(
                    queue_version_id=new_qv_id, theme_id=qv["theme_id"],
                    event_kind="ENQUEUED_HELD", actor=builder,
                    held_diagnostics=tuple(diagnostics),
                    prior_queue_version_id=qv["queue_version_id"],
                    requeue_reason="CAS_CONFLICT_REQUEUE")
            else:
                self._queue_event(
                    queue_version_id=new_qv_id, theme_id=qv["theme_id"],
                    event_kind="ENQUEUED_PENDING", actor=builder,
                    prior_queue_version_id=qv["queue_version_id"],
                    requeue_reason="CAS_CONFLICT_REQUEUE")
            outcome["failure_code"] = "CAS_CONFLICT"
            outcome["new_queue_version_id"] = new_qv_id
            return outcome

    def _register_attempt(self, *, draft: dict, approval: dict,
                          executor: dict) -> dict:
        # Round-4 group 5: the persisted approved_command_item_id is
        # verified against the draft's command_id at attempt
        # registration too (execute() checks it at its entry; round 3
        # never re-checked it here, so a value swapped between the
        # two reads would key the attempt to a different command).
        if approval["approved_command_item_id"] != draft["command_id"]:
            raise CmdContractError(
                "approval approved_command_item_id "
                f"{approval['approved_command_item_id']!r} does not "
                f"equal the draft command_id {draft['command_id']!r} "
                "at attempt registration; refused (SS3.13, round-4 "
                "group 5)")
        # S2: the key derives from the persisted approved item id.
        key = execution_idempotency_key(
            approval["approval_id"], approval["approved_command_item_id"])
        # Round-2 item 23: the attempt carries the SS7.4.1 registered
        # attempt_digest over the frozen 11-key CommandAttempt set and
        # the frozen attempt_started_at field name; round 1 stored an
        # ad-hoc row with started_at and no digest.
        fields = {
            "attempt_id": _uid("att"),
            "attempt_started_at": _now(),
            "command_digest": draft["command_digest"],
            "command_group_id": draft["command_group_id"],
            "command_id": draft["command_id"],
            "environment_binding": self._binding,
            "execution_idempotency_key": key,
            "executor_principal_id": executor["principal_id"],
            "executor_principal_kind": executor["principal_kind"],
            "executor_verified_identity_ref":
                executor["identity_registration_id"],
            "group_attempt_id": None,
        }
        row = {
            "attempt_id": fields["attempt_id"],
            "attempt_started_at": fields["attempt_started_at"],
            "command_digest": fields["command_digest"],
            "command_group_id": fields["command_group_id"],
            "command_id": fields["command_id"],
            "execution_idempotency_key": key,
            "executor_principal_id": fields["executor_principal_id"],
            "executor_principal_kind": fields["executor_principal_kind"],
            "executor_verified_identity_ref":
                fields["executor_verified_identity_ref"],
            "group_attempt_id": None,
            "environment_binding_digest": self._binding.binding_digest,
            "attempt_digest": digest_of("CommandAttempt", fields),
        }
        self._store.insert_row("command_attempt", row)
        return row

    def _result_event(self, *, attempt: dict, result_status: str,
                      termination_kind: str | None,
                      failure_audit_ref: str | None,
                      recorded_by: dict,
                      receipt_ref: str | None = None) -> dict:
        # Round-2 item 10: the SS3.4 pairing table is enforced at the
        # write entry against the closed sets (round 1 checked the
        # status against a literal set and the termination not at all):
        #   COMMIT_UNKNOWN -> termination None;
        #   SUCCEEDED -> NORMAL_COMPLETION, receipt_ref required,
        #     failure_audit_ref None, recorded_by = the attempt's own
        #     executor (CMD_EXECUTOR, same principal);
        #   FAILED -> TECHNICAL_FAILURE, recorded_by = failure auditor;
        #   BLOCKED -> termination in {DETERMINISTIC_REJECTION,
        #     WITHDRAWN_BEFORE_COMMIT, CONSISTENCY_VIOLATION},
        #     failure_audit_ref required, recorded_by = failure auditor.
        from core.contracts.cmd import (
            ATTEMPT_RESULT_STATUSES, ATTEMPT_TERMINATION_KINDS,
        )
        _closed(result_status, ATTEMPT_RESULT_STATUSES, "result_status")
        if termination_kind is not None:
            _closed(termination_kind, ATTEMPT_TERMINATION_KINDS,
                    "attempt_termination_kind")
        if result_status == "COMMIT_UNKNOWN":
            if termination_kind is not None:
                raise CmdContractError(
                    "COMMIT_UNKNOWN requires attempt_termination_kind "
                    "None (SS3.4)")
            # Round-4 group 4: COMMIT_UNKNOWN carries no failure
            # audit (there is no failure determination yet).
            if failure_audit_ref is not None:
                raise CmdContractError(
                    "COMMIT_UNKNOWN requires failure_audit_ref None "
                    "(SS3.4)")
            if receipt_ref is not None:
                raise CmdContractError(
                    "COMMIT_UNKNOWN requires receipt_ref None (SS3.4)")
        elif result_status == "SUCCEEDED":
            if termination_kind != "NORMAL_COMPLETION":
                raise CmdContractError(
                    "SUCCEEDED requires attempt_termination_kind "
                    "NORMAL_COMPLETION (SS3.4)")
            if not receipt_ref:
                raise CmdContractError(
                    "SUCCEEDED requires receipt_ref (SS3.4)")
            if failure_audit_ref is not None:
                raise CmdContractError(
                    "SUCCEEDED requires failure_audit_ref None (SS3.4)")
        elif result_status == "FAILED":
            if termination_kind != "TECHNICAL_FAILURE":
                raise CmdContractError(
                    "FAILED requires attempt_termination_kind "
                    "TECHNICAL_FAILURE (SS3.4)")
            # Round-4 group 4: FAILED must name its failure audit,
            # and -- like every non-SUCCEEDED status -- carries no
            # receipt.
            if not failure_audit_ref:
                raise CmdContractError(
                    "FAILED requires failure_audit_ref (SS3.4)")
            if receipt_ref is not None:
                raise CmdContractError(
                    "FAILED requires receipt_ref None (SS3.4)")
        elif result_status == "BLOCKED":
            if termination_kind not in (
                    "DETERMINISTIC_REJECTION", "WITHDRAWN_BEFORE_COMMIT",
                    "CONSISTENCY_VIOLATION"):
                raise CmdContractError(
                    "BLOCKED requires attempt_termination_kind in "
                    "{DETERMINISTIC_REJECTION, WITHDRAWN_BEFORE_COMMIT, "
                    "CONSISTENCY_VIOLATION} (SS3.4)")
            if not failure_audit_ref:
                raise CmdContractError(
                    "BLOCKED requires failure_audit_ref (SS3.4)")
            if receipt_ref is not None:
                raise CmdContractError(
                    "BLOCKED requires receipt_ref None (SS3.4)")
        if result_status in ("SUCCEEDED", "COMMIT_UNKNOWN"):
            if recorded_by["principal_kind"] != "CMD_EXECUTOR" or \
                    recorded_by["principal_id"] != \
                    attempt["executor_principal_id"]:
                raise CmdContractError(
                    "SUCCEEDED / COMMIT_UNKNOWN result events are "
                    "recorded by the attempt's own executor (SS3.4)")
        else:
            if recorded_by["principal_kind"] != "CMD_FAILURE_AUDITOR":
                raise CmdContractError(
                    "BLOCKED / FAILED result events are recorded by "
                    "CMD_FAILURE_AUDITOR (SS3.4)")
        # Round-2 item 23: the frozen 17-key CommandAttemptResultEvent
        # set and result_digest; round 1 used result_event_id /
        # event_digest and an ad-hoc sorted-field digest.
        fields = {
            "attempt_id": attempt["attempt_id"],
            "attempt_result_event_id": _uid("arev"),
            "attempt_termination_kind": termination_kind,
            "command_group_id": attempt["command_group_id"],
            "command_id": attempt["command_id"],
            "execution_idempotency_key":
                attempt["execution_idempotency_key"],
            "executor_principal_id": attempt["executor_principal_id"],
            "executor_principal_kind": attempt["executor_principal_kind"],
            "executor_verified_identity_ref":
                attempt["executor_verified_identity_ref"],
            "failure_audit_ref": failure_audit_ref,
            "finished_at": _now(),
            "group_attempt_id": attempt["group_attempt_id"],
            "receipt_ref": receipt_ref,
            "recorded_by_principal_id": recorded_by["principal_id"],
            "recorded_by_principal_kind": recorded_by["principal_kind"],
            "recorded_by_verified_identity_ref":
                recorded_by["identity_registration_id"],
            "result_status": result_status,
        }
        row = dict(fields)
        row["result_digest"] = digest_of(
            "CommandAttemptResultEvent", fields)
        self._store.insert_row("command_attempt_result_event", row)
        return row

    def _finalise_blocked_in_tx(self, *, draft: dict, attempt: dict,
                                auditor: dict, failure_code: str,
                                detail_ref: str) -> dict:
        """SS7.3 step 4 trio, written inside the caller's locked
        transaction: failure audit -> BLOCKED result event ->
        COMMAND_BLOCKED_TERMINAL queue event."""
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        audit = self._failed_audit(
            command_id=draft["command_id"],
            attempt_id=attempt["attempt_id"],
            attempt_kind="COMMAND_ATTEMPT",
            failure_class="EXECUTION_FAILURE",
            failure_code=failure_code, failure_outcome="BLOCKED",
            failure_detail_ref=detail_ref, principal=auditor,
            rollback_confirmed=True)
        result = self._result_event(
            attempt=attempt, result_status="BLOCKED",
            termination_kind="DETERMINISTIC_REJECTION",
            failure_audit_ref=audit["failed_audit_id"],
            recorded_by=auditor)
        self._queue_event(
            queue_version_id=draft["queue_version_id"],
            theme_id=qv["theme_id"],
            event_kind="COMMAND_BLOCKED_TERMINAL", actor=auditor,
            linked_record_kind="SINGLE_ATTEMPT_RESULT_EVENT",
            linked_record_ref=result["attempt_result_event_id"])
        return {"state": "BLOCKED", "result": result, "audit": audit}

    def _deterministic_rejection(self, *, draft: dict, approval: dict,
                                 executor: dict, auditor: dict,
                                 failure_code: str,
                                 detail_ref: str) -> dict:
        # S4: attempt registration and the auditor finalisation run in
        # the SAME locked transaction (round 1 registered the attempt
        # outside the finalise transaction).
        with self._store.transaction():
            self._store.acquire_environment_lock(
                environment_lock_key(self._binding.binding_digest))
            # Round-3 item 18: decisive state re-verified inside the
            # lock before the attempt is registered (queue state,
            # approval not withdrawn, no prior attempt under this
            # execution key).
            self._recheck_decisive_state_in_lock(
                draft=draft, approval=approval, auditor=auditor)
            attempt = self._register_attempt(
                draft=draft, approval=approval, executor=executor)
            return self._finalise_blocked_in_tx(
                draft=draft, attempt=attempt, auditor=auditor,
                failure_code=failure_code, detail_ref=detail_ref)


def _retuple(value):
    """Deep list->tuple conversion for values read back from a
    stored JSON payload (round-4 group 3): ordinary drafts now carry
    real review/readback matrices, whose entries persist as JSON
    lists; the canonical encoder accepts tuples only, so approval
    digest fields rebuild the tuple shape exactly."""
    if isinstance(value, list):
        return tuple(_retuple(v) for v in value)
    if isinstance(value, dict):
        return {k: _retuple(v) for k, v in value.items()}
    return value


def _to_jsonable(value):
    from datetime import date, datetime
    from decimal import Decimal
    from enum import Enum
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, EnvironmentBinding):
        return dict(value.as_fields(), binding_digest=value.binding_digest)
    if isinstance(value, dict):
        return {k: _to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_to_jsonable(v) for v in value]
    return value
