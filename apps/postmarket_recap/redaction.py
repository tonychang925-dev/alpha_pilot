"""Client-facing redaction, result-only & anti-internal-leak gate.

Enforces AP-RECAP-01 client HTML standards before any artifact is emitted:
- Result-only: zero raw JSON dumps (``<pre>``), zero internal system/pipeline
  words, zero internal limitation/disclosure blocks.
- Zero external asset references (100% inline SVG & inline CSS).
- Zero hits on ``STRUCTURAL_T3_MARKERS`` and raw redaction patterns.
- Zero belief-score numeric keys.
- Tony's closed terminology: capital flow is always「Tushare 大单资金净额」,
  never「主力净流入」.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Sequence

from engines.support_engine.m13_report import (
    STRUCTURAL_T3_MARKERS,
    _has_external_ref,
)


class ClientRenderBlocked(RuntimeError):
    """Fail-closed exception raised when rendered HTML violates client standards."""


# Closed list of internal pipeline / governance / engineering terms that must
# never appear in customer-facing recap HTML.
INTERNAL_EXACT_SUBSTRINGS: tuple[str, ...] = (
    "NOT_APPROVED",
    "WITHHELD",
    "INTERNAL_PREVIEW",
    "STALE_CHECK_UNKNOWN",
    "CURRENT_READ",
    "DB-LIVE-001",
    "AP_R26",
    "AP-R26",
    "RS-05",
    "RS05",
    "pinned_version_ref",
    "content_digest",
    "structured_payload",
    "handover_edge",
    "idempotent_reused",
    "target_scope_key",
    "audit_only_pinned_refs",
    "deferred_gap",
    "limitations_and_open_disclosures",
    "BLOCKED_LIMIT_FACT_COVERAGE",
    "M02_SCOPE_COMPLETENESS_UNPROVEN",
    "OQ_01_OPEN",
    "FORMAL_S_LEG",
    "NOT_ENABLED",
    "T1_BODY_CRITICAL",
    "T2_APPENDIX_GENERAL",
    "T3_INTERNAL_ONLY",
    "e2e_stage",
    "e2e_2026",
    "alphapilot_m12",
    "alphapilot_cmd_iso",
    "stock_data_test",
    "subject_stock_daily_snapshot",
    "stock_fund_flow_daily",
    "index_daily_kline",
    "subject_rank_daily",
    "mainline_registry",
    "mainline_live",
    "PGPASSFILE",
    "data-disclosure-code",
    "DATA_QUALITY_AND_LIMITS",
    "限制说明",
    "内部预览",
    "内部验收锚",
    "上游交接边",
    "正式 S 腿",
    "过时检查",
    "非 AlphaPilot 正式历史",
    "未批准",
    "不可发布",
    "禁栏目",
    # Tony closed ruling: never call Tushare large-order net flow 主力净流入
    "主力净流入",
    # Tony closed ruling (2026-12-31): never abbreviate 唯一活跃主线 as 唯一主线
    "唯一主线",
)

# Word-boundary internal identifiers (module IDs, ports, DB terms, PIT/CW/WR/PA4).
INTERNAL_REGEX_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("module_code", re.compile(r"\bM(?:0[1-9]|1[0-4])\b")),
    ("port_cw_wr", re.compile(r"\b(?:CW|WR|PIT|PA4)\b")),
    ("raw_json_pre", re.compile(r"<\s*pre\b", re.IGNORECASE)),
    ("raw_json_key", re.compile(r'"(?:artifact_status|save_status|publish_eligibility|diagnostic_codes|slot_id)"\s*:')),
    ("local_path_or_host", re.compile(r"(?:/Users/|127\.0\.0\.1|localhost|postgresql://|5432\b|5434\b)")),
    ("internal_repo_or_agent", re.compile(
        r"\b(?:ai-theme-knowledge|ai_theme_app|tonychang|openclaw|hermes|"
        r"clare|mira|julia|lily|silvia|jane|luna|tony|muse)\b",
        re.IGNORECASE,
    )),
    ("belief_score_key", re.compile(
        r"(?:belief_score|belief_index|belief_total_score|confidence_percent|"
        r"confidence_percentage|conviction_score|信念总分|信念指数|置信百分比)",
        re.IGNORECASE,
    )),
)

_SVG_OPEN_RE = re.compile(r"<svg\b", re.IGNORECASE)
_SVG_CLOSE_RE = re.compile(r"</svg\s*>", re.IGNORECASE)


@dataclass(frozen=True)
class RedactionAuditResult:
    passed: bool
    svg_chart_count: int
    external_ref_detected: bool
    violations: tuple[str, ...]


def audit_client_html(
    html_text: str,
    *,
    extra_redaction_terms: Sequence[str] = (),
    require_charts: bool = True,
) -> RedactionAuditResult:
    """Scan rendered customer HTML for charts, inline-only, result-only & redaction."""
    if not isinstance(html_text, str) or not html_text.strip():
        return RedactionAuditResult(False, 0, False, ("empty_html",))

    violations: list[str] = []
    svg_open = len(_SVG_OPEN_RE.findall(html_text))
    svg_close = len(_SVG_CLOSE_RE.findall(html_text))
    if svg_open != svg_close:
        violations.append(f"unbalanced_svg_tags: open={svg_open} close={svg_close}")
    if require_charts and svg_open <= 0:
        violations.append("zero_inline_svg_charts")

    ext_ref = _has_external_ref(html_text)
    if ext_ref:
        violations.append("external_reference_detected")

    for marker in STRUCTURAL_T3_MARKERS:
        if marker in html_text:
            violations.append(f"t3_marker:{marker}")

    for term in INTERNAL_EXACT_SUBSTRINGS:
        if term in html_text:
            violations.append(f"internal_term:{term}")

    for label, pattern in INTERNAL_REGEX_PATTERNS:
        m = pattern.search(html_text)
        if m is not None:
            violations.append(f"internal_pattern:{label}:{m.group(0)}")

    for term in extra_redaction_terms:
        if term and term in html_text:
            violations.append(f"redaction_raw:{term}")

    return RedactionAuditResult(
        passed=not violations,
        svg_chart_count=svg_open,
        external_ref_detected=ext_ref,
        violations=tuple(violations),
    )


def assert_client_html_clean(
    html_text: str,
    *,
    extra_redaction_terms: Sequence[str] = (),
    require_charts: bool = True,
) -> RedactionAuditResult:
    result = audit_client_html(
        html_text,
        extra_redaction_terms=extra_redaction_terms,
        require_charts=require_charts,
    )
    if not result.passed:
        raise ClientRenderBlocked(
            "Client HTML failed redaction/result-only audit: "
            + ", ".join(result.violations)
        )
    return result
