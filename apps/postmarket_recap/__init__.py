"""AlphaPilot post-market recap production entrypoint package."""

from apps.postmarket_recap.cli import run_postmarket_recap
from apps.postmarket_recap.consumer import (
    M14RecapViewModel,
    build_view_model_from_assets,
    load_view_model_from_m14,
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

__all__ = [
    "ClientRenderBlocked",
    "M14RecapViewModel",
    "RedactionAuditResult",
    "RenderedClientRecap",
    "assert_client_html_clean",
    "audit_client_html",
    "build_view_model_from_assets",
    "load_view_model_from_m14",
    "render_client_recap_html",
    "run_postmarket_recap",
]
