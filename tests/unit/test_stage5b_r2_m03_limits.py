"""Stage-5b r2: M03 COMPLETE + deferred limits aligned to the contract.

Mira #15 7725136150, code alignment only: M03 Contract section 3.4 and
U-M03-03B make COMPLETE plus the mandatory Phase 1A deferred gaps
PUBLISHABLE_WITH_LIMITS, and the M10 M03 binding guard (SAVED, pinned
ref, stock, date, CURRENT_READ, cutoff) never forbade that combination.

Real contract DTOs through the real shipped validator, E1 state resolver
and ceiling function.  No doubles at any layer, no ports, no database.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import unittest

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m10 import (
    CandidateChannelStatus, M03StockBinding, M03StockTechnicalView,
    PinnedM03ReadResult, PriorAnchorAggregateState,
)
from engines.theme_engine.m10_role_research import (
    _cap_e1_state_for_m03_limits, _is_valid_saved_eligibility_combo,
    _validate_pinned_m03_read, resolve_e1_artifact_state,
)

DAY = date(2026, 12, 7)
CUTOFF = datetime(2026, 12, 7, 15, 59, 59, tzinfo=timezone.utc)
REF = "m12:m03:20261207:600519.SH:v1"
DIAG = Diagnostic(
    code="M03_PHASE1A_DEFERRED_RC03_3",
    message="Phase 1A deferred; support/resistance validity criteria TBD",
    field="deferred_gaps", key=("600519.SH",))


def _view(status, eligibility):
    return M03StockTechnicalView(
        pinned_version_ref=REF, save_status=SaveStatus.SAVED,
        publish_eligibility=eligibility, artifact_status=status,
        stock_id="600519.SH", exchange="SSE", trade_date=DAY,
        cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
        rc03_1_status=ArtifactStatus.COMPLETE,
        rc03_2_status=ArtifactStatus.COMPLETE, rc5_below_ma10=False,
        deferred_rc03_3_4_status=ArtifactStatus.NOT_EVALUABLE,
        blocked_source_permission=False, diagnostics=(DIAG,))


def _validate(view):
    diags = []
    status, non_sse, returned = _validate_pinned_m03_read(
        PinnedM03ReadResult(ArtifactStatus.COMPLETE, view, ()),
        binding=M03StockBinding("600519.SH", REF),
        expected_trade_date=DAY, req_utc=CUTOFF, diags=diags)
    return status, non_sse, returned, diags


def _complete_e1_state():
    return resolve_e1_artifact_state(
        p_anchor=PriorAnchorAggregateState.PA1_PRESENT,
        f_obs_status=ArtifactStatus.COMPLETE, f_obs_coexisting_ne=False,
        candidate_channel_status=CandidateChannelStatus.COMPLETE,
        invariants_passed=True)


class M03LimitsR2Test(unittest.TestCase):
    def test_complete_with_limits_accepted_and_e1_capped(self):
        view = _view(ArtifactStatus.COMPLETE,
                     PublishEligibility.PUBLISHABLE_WITH_LIMITS)
        status, non_sse, returned, diags = _validate(view)
        self.assertEqual((ArtifactStatus.COMPLETE, False), (status, non_sse))
        # No M03 layer rewritten; deferred slot and diagnostics verbatim.
        self.assertIs(returned, view)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE,
                         returned.deferred_rc03_3_4_status)
        self.assertEqual([DIAG], diags)
        uncapped = _complete_e1_state()
        self.assertEqual((ArtifactStatus.COMPLETE, False,
                          PublishEligibility.PUBLISHABLE), uncapped)
        self.assertEqual(
            (ArtifactStatus.PARTIAL, False,
             PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            _cap_e1_state_for_m03_limits(
                uncapped, m03_publishable_with_limits=True))
        self.assertEqual(uncapped, _cap_e1_state_for_m03_limits(
            uncapped, m03_publishable_with_limits=False))

    def test_complete_withheld_refused(self):
        status, _, _, diags = _validate(
            _view(ArtifactStatus.COMPLETE, PublishEligibility.WITHHELD))
        self.assertEqual(ArtifactStatus.BLOCKED, status)
        self.assertEqual("M10_M03_BINDING_OR_UNPINNED_BLOCKED", diags[-1].code)

    def test_partial_publishable_refused(self):
        status, _, _, diags = _validate(
            _view(ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE))
        self.assertEqual(ArtifactStatus.BLOCKED, status)
        self.assertEqual("M10_M03_BINDING_OR_UNPINNED_BLOCKED", diags[-1].code)

    def test_heavier_states_never_raised_by_the_ceiling(self):
        for state in (
                (ArtifactStatus.PARTIAL, False,
                 PublishEligibility.PUBLISHABLE_WITH_LIMITS),
                (ArtifactStatus.NOT_EVALUABLE, True,
                 PublishEligibility.WITHHELD),
                (ArtifactStatus.UNKNOWN, False,
                 PublishEligibility.PUBLISHABLE_WITH_LIMITS),
                (ArtifactStatus.UNKNOWN, True, PublishEligibility.WITHHELD),
                (ArtifactStatus.BLOCKED, False, PublishEligibility.WITHHELD),
                (ArtifactStatus.FAILED, False, PublishEligibility.WITHHELD)):
            with self.subTest(state=state[0]):
                self.assertEqual(state, _cap_e1_state_for_m03_limits(
                    state, m03_publishable_with_limits=True))

    def test_saved_rc08a_m09_combo_guard_untouched(self):
        # The r2 alignment is M03-only: a saved RC-08a/M09 artifact that
        # is COMPLETE + PUBLISHABLE_WITH_LIMITS is still illegal there.
        self.assertFalse(_is_valid_saved_eligibility_combo(
            ArtifactStatus.COMPLETE,
            PublishEligibility.PUBLISHABLE_WITH_LIMITS, False))
        self.assertTrue(_is_valid_saved_eligibility_combo(
            ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE, False))


if __name__ == "__main__":
    unittest.main()
