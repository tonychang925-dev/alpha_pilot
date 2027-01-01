"""AlphaPilot post-market recap production entrypoint package."""

from apps.postmarket_recap.cli import run_postmarket_recap
from apps.postmarket_recap.consumer import (
    M14RecapViewModel,
    THEME_FUND_SCOPE_M07_LEGACY,
    build_view_model_from_assets,
    load_theme_fund_snapshot,
    load_view_model_from_m14,
    validate_theme_fund_snapshot_doc,
)
from apps.postmarket_recap.redaction import (
    ClientRenderBlocked,
    RedactionAuditResult,
    assert_client_html_clean,
    audit_client_html,
)
from apps.postmarket_recap.renderer import (
    RenderedClientRecap,
    render_client_recap_html,
)
from apps.postmarket_recap.rulings import (
    DEFAULT_MAINLINE_RULINGS_PATH,
    MainlineRulingRecord,
    MainlineRulingValidationError,
    MainlineRulingsRegistry,
    load_mainline_rulings,
    select_active_ruling,
)

__all__ = [
    "ClientRenderBlocked",
    "DEFAULT_MAINLINE_RULINGS_PATH",
    "M14RecapViewModel",
    "MainlineRulingRecord",
    "MainlineRulingValidationError",
    "MainlineRulingsRegistry",
    "RedactionAuditResult",
    "RenderedClientRecap",
    "THEME_FUND_SCOPE_M07_LEGACY",
    "assert_client_html_clean",
    "audit_client_html",
    "build_view_model_from_assets",
    "load_mainline_rulings",
    "load_theme_fund_snapshot",
    "load_view_model_from_m14",
    "render_client_recap_html",
    "run_postmarket_recap",
    "select_active_ruling",
    "validate_theme_fund_snapshot_doc",
]
