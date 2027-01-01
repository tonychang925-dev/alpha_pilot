"""Versioned mainline ruling registry and strict fail-closed loader.

Stores explicit research-lead mainline rulings (e.g., Tony's 2026-12-31 ruling
upgrading 网络安全 to formal sole active mainline with dual anchors 天融信
002212 / 电科网安 002268 while keeping other mainlines not-faded-but-inactive)
as versioned in-repo data, strictly separated from RS-05 ``mainline_live``
database records.

All schema, field, type, date, and terminology validations fail closed by
raising ``MainlineRulingValidationError`` (subclass of ``Stage4Blocked``); no
entry is ever silently ignored or defaulted.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Mapping

from runtime.e2e_stage4_adapters import Stage4Blocked

MAINLINE_RULINGS_SCHEMA_VERSION = "AP-RECAP-MAINLINE-RULINGS-v1"
DEFAULT_MAINLINE_RULINGS_PATH = Path(__file__).resolve().with_name("mainline_rulings.json")

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STOCK_CODE_RE = re.compile(r"^\d{6}$")

VALID_MAINLINE_STATUSES: frozenset[str] = frozenset({
    "formal_sole_active",
    "formal_active",
})
VALID_OTHER_MAINLINES_STATES: frozenset[str] = frozenset({
    "not_faded_inactive",
    "active",
    "faded",
})
FORBIDDEN_RULING_ABBREVIATION = "唯一主线"

_ROOT_KEYS: frozenset[str] = frozenset({"schema_version", "rulings"})
_RULING_REQUIRED_KEYS: frozenset[str] = frozenset({
    "ruling_id",
    "effective_date",
    "source",
    "ruling_text",
    "active_mainlines",
    "other_mainlines_state",
    "other_mainlines_statement",
    "mainline_live_recorded",
})
_RULING_OPTIONAL_KEYS: frozenset[str] = frozenset({
    "superseded_date",
    "mainline_live_note",
})
_ACTIVE_MAINLINE_KEYS: frozenset[str] = frozenset({
    "mainline_name",
    "status",
    "anchors",
})
_ANCHOR_KEYS: frozenset[str] = frozenset({"name", "stock_code"})


class MainlineRulingValidationError(Stage4Blocked):
    """Fail-closed error raised when a mainline rulings file or record is invalid."""


@dataclass(frozen=True)
class MainlineAnchor:
    name: str
    stock_code: str


@dataclass(frozen=True)
class ActiveMainlineEntry:
    mainline_name: str
    status: str
    anchors: tuple[MainlineAnchor, ...]


@dataclass(frozen=True)
class MainlineRulingRecord:
    ruling_id: str
    effective_date: date
    superseded_date: date | None
    source: str
    ruling_text: str
    active_mainlines: tuple[ActiveMainlineEntry, ...]
    other_mainlines_state: str
    other_mainlines_statement: str
    mainline_live_recorded: bool
    mainline_live_note: str | None = None


@dataclass(frozen=True)
class MainlineRulingsRegistry:
    schema_version: str
    rulings: tuple[MainlineRulingRecord, ...]
    source_path: Path | None
    content_sha256: str


def _require_non_empty_str(obj: Mapping[str, Any], key: str, ctx: str) -> str:
    if key not in obj:
        raise MainlineRulingValidationError(f"{ctx}: missing required field '{key}'")
    val = obj[key]
    if not isinstance(val, str) or not val.strip():
        raise MainlineRulingValidationError(
            f"{ctx}: field '{key}' must be a non-empty string"
        )
    return val.strip()


def _parse_strict_iso_date(value: Any, field_name: str, ctx: str) -> date:
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        raise MainlineRulingValidationError(
            f"{ctx}: field '{field_name}' must be strict YYYY-MM-DD date string, got {value!r}"
        )
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise MainlineRulingValidationError(
            f"{ctx}: field '{field_name}' is not a valid calendar date: {value!r}"
        ) from exc


def _check_keys(
    obj: Mapping[str, Any],
    required: frozenset[str],
    optional: frozenset[str],
    ctx: str,
) -> None:
    keys = set(obj.keys())
    missing = sorted(required - keys)
    if missing:
        raise MainlineRulingValidationError(
            f"{ctx}: missing required field(s): {', '.join(missing)}"
        )
    unknown = sorted(keys - (required | optional))
    if unknown:
        raise MainlineRulingValidationError(
            f"{ctx}: unexpected field(s): {', '.join(unknown)}"
        )


def _parse_anchor(raw: Any, ctx: str) -> MainlineAnchor:
    if not isinstance(raw, Mapping):
        raise MainlineRulingValidationError(f"{ctx}: anchor must be a JSON object")
    _check_keys(raw, _ANCHOR_KEYS, frozenset(), ctx)
    name = _require_non_empty_str(raw, "name", ctx)
    stock_code = _require_non_empty_str(raw, "stock_code", ctx)
    if not _STOCK_CODE_RE.match(stock_code):
        raise MainlineRulingValidationError(
            f"{ctx}: stock_code must be 6 digits, got {stock_code!r}"
        )
    return MainlineAnchor(name=name, stock_code=stock_code)


def _parse_active_mainline(raw: Any, ctx: str) -> ActiveMainlineEntry:
    if not isinstance(raw, Mapping):
        raise MainlineRulingValidationError(f"{ctx}: active_mainline must be a JSON object")
    _check_keys(raw, _ACTIVE_MAINLINE_KEYS, frozenset(), ctx)
    mainline_name = _require_non_empty_str(raw, "mainline_name", ctx)
    status = _require_non_empty_str(raw, "status", ctx)
    if status not in VALID_MAINLINE_STATUSES:
        raise MainlineRulingValidationError(
            f"{ctx}: invalid status {status!r}; allowed={sorted(VALID_MAINLINE_STATUSES)}"
        )
    raw_anchors = raw.get("anchors")
    if not isinstance(raw_anchors, list) or not raw_anchors:
        raise MainlineRulingValidationError(
            f"{ctx}: 'anchors' must be a non-empty list"
        )
    anchors: list[MainlineAnchor] = []
    seen_codes: set[str] = set()
    for a_idx, raw_anchor in enumerate(raw_anchors):
        anchor = _parse_anchor(raw_anchor, f"{ctx}.anchors[{a_idx}]")
        if anchor.stock_code in seen_codes:
            raise MainlineRulingValidationError(
                f"{ctx}: duplicate anchor stock_code {anchor.stock_code!r}"
            )
        seen_codes.add(anchor.stock_code)
        anchors.append(anchor)
    return ActiveMainlineEntry(
        mainline_name=mainline_name,
        status=status,
        anchors=tuple(anchors),
    )


def _parse_ruling(raw: Any, idx: int) -> MainlineRulingRecord:
    ctx = f"rulings[{idx}]"
    if not isinstance(raw, Mapping):
        raise MainlineRulingValidationError(f"{ctx}: ruling must be a JSON object")
    _check_keys(raw, _RULING_REQUIRED_KEYS, _RULING_OPTIONAL_KEYS, ctx)

    ruling_id = _require_non_empty_str(raw, "ruling_id", ctx)
    effective_date = _parse_strict_iso_date(raw["effective_date"], "effective_date", ctx)

    raw_superseded = raw.get("superseded_date")
    superseded_date: date | None = None
    if raw_superseded is not None:
        superseded_date = _parse_strict_iso_date(raw_superseded, "superseded_date", ctx)
        if superseded_date <= effective_date:
            raise MainlineRulingValidationError(
                f"{ctx}: superseded_date ({superseded_date.isoformat()}) must be "
                f"strictly after effective_date ({effective_date.isoformat()})"
            )

    source = _require_non_empty_str(raw, "source", ctx)
    ruling_text = _require_non_empty_str(raw, "ruling_text", ctx)
    if FORBIDDEN_RULING_ABBREVIATION in ruling_text:
        raise MainlineRulingValidationError(
            f"{ctx}: ruling_text must not abbreviate to '{FORBIDDEN_RULING_ABBREVIATION}'"
        )

    raw_active = raw.get("active_mainlines")
    if not isinstance(raw_active, list) or not raw_active:
        raise MainlineRulingValidationError(
            f"{ctx}: 'active_mainlines' must be a non-empty list"
        )
    active_entries: list[ActiveMainlineEntry] = []
    seen_names: set[str] = set()
    for m_idx, raw_entry in enumerate(raw_active):
        entry = _parse_active_mainline(raw_entry, f"{ctx}.active_mainlines[{m_idx}]")
        if entry.mainline_name in seen_names:
            raise MainlineRulingValidationError(
                f"{ctx}: duplicate active mainline_name {entry.mainline_name!r}"
            )
        seen_names.add(entry.mainline_name)
        active_entries.append(entry)

    if any(e.status == "formal_sole_active" for e in active_entries) and len(active_entries) != 1:
        raise MainlineRulingValidationError(
            f"{ctx}: status 'formal_sole_active' requires exactly 1 active mainline"
        )

    other_state = _require_non_empty_str(raw, "other_mainlines_state", ctx)
    if other_state not in VALID_OTHER_MAINLINES_STATES:
        raise MainlineRulingValidationError(
            f"{ctx}: invalid other_mainlines_state {other_state!r}; "
            f"allowed={sorted(VALID_OTHER_MAINLINES_STATES)}"
        )
    other_stmt = _require_non_empty_str(raw, "other_mainlines_statement", ctx)
    if FORBIDDEN_RULING_ABBREVIATION in other_stmt:
        raise MainlineRulingValidationError(
            f"{ctx}: other_mainlines_statement must not contain '{FORBIDDEN_RULING_ABBREVIATION}'"
        )

    recorded = raw.get("mainline_live_recorded")
    if type(recorded) is not bool:
        raise MainlineRulingValidationError(
            f"{ctx}: 'mainline_live_recorded' must be boolean, got {type(recorded).__name__}"
        )

    raw_note = raw.get("mainline_live_note")
    note: str | None = None
    if raw_note is not None:
        if not isinstance(raw_note, str) or not raw_note.strip():
            raise MainlineRulingValidationError(
                f"{ctx}: 'mainline_live_note' must be null or a non-empty string"
            )
        note = raw_note.strip()

    return MainlineRulingRecord(
        ruling_id=ruling_id,
        effective_date=effective_date,
        superseded_date=superseded_date,
        source=source,
        ruling_text=ruling_text,
        active_mainlines=tuple(active_entries),
        other_mainlines_state=other_state,
        other_mainlines_statement=other_stmt,
        mainline_live_recorded=recorded,
        mainline_live_note=note,
    )


def parse_mainline_rulings(
    raw: Any,
    *,
    source_path: Path | None = None,
    content_sha256: str = "",
) -> MainlineRulingsRegistry:
    """Strictly validate parsed JSON into ``MainlineRulingsRegistry``."""
    if not isinstance(raw, Mapping):
        raise MainlineRulingValidationError("mainline rulings root must be a JSON object")
    _check_keys(raw, _ROOT_KEYS, frozenset(), "root")

    schema_version = _require_non_empty_str(raw, "schema_version", "root")
    if schema_version != MAINLINE_RULINGS_SCHEMA_VERSION:
        raise MainlineRulingValidationError(
            f"unsupported mainline rulings schema_version {schema_version!r}; "
            f"expected {MAINLINE_RULINGS_SCHEMA_VERSION!r}"
        )

    raw_rulings = raw.get("rulings")
    if not isinstance(raw_rulings, list):
        raise MainlineRulingValidationError("root: 'rulings' must be a JSON list")

    parsed: list[MainlineRulingRecord] = []
    seen_ids: set[str] = set()
    seen_dates: set[date] = set()
    for idx, item in enumerate(raw_rulings):
        rec = _parse_ruling(item, idx)
        if rec.ruling_id in seen_ids:
            raise MainlineRulingValidationError(
                f"duplicate ruling_id {rec.ruling_id!r}"
            )
        if rec.effective_date in seen_dates:
            raise MainlineRulingValidationError(
                f"duplicate effective_date {rec.effective_date.isoformat()}"
            )
        seen_ids.add(rec.ruling_id)
        seen_dates.add(rec.effective_date)
        parsed.append(rec)

    parsed.sort(key=lambda r: r.effective_date)
    return MainlineRulingsRegistry(
        schema_version=schema_version,
        rulings=tuple(parsed),
        source_path=source_path,
        content_sha256=content_sha256,
    )


def load_mainline_rulings(
    path: Path = DEFAULT_MAINLINE_RULINGS_PATH,
) -> MainlineRulingsRegistry:
    """Load and strictly validate a versioned mainline rulings JSON file."""
    ruling_path = Path(path)
    if not ruling_path.is_file():
        raise MainlineRulingValidationError(
            f"mainline rulings file not found: {ruling_path}"
        )
    try:
        raw_bytes = ruling_path.read_bytes()
    except OSError as exc:
        raise MainlineRulingValidationError(
            f"failed to read mainline rulings file {ruling_path}: {exc}"
        ) from exc
    content_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    try:
        parsed_json = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MainlineRulingValidationError(
            f"invalid JSON in mainline rulings file {ruling_path}: {exc}"
        ) from exc
    return parse_mainline_rulings(
        parsed_json,
        source_path=ruling_path,
        content_sha256=content_sha256,
    )


def select_active_ruling(
    registry: MainlineRulingsRegistry,
    trade_date: date,
) -> MainlineRulingRecord | None:
    """Return the latest active ruling for ``trade_date``, or None if before effective_date."""
    if type(trade_date) is not date:
        raise MainlineRulingValidationError(
            f"trade_date must be exact datetime.date, got {type(trade_date).__name__}"
        )
    applicable = [
        r
        for r in registry.rulings
        if r.effective_date <= trade_date
        and (r.superseded_date is None or trade_date < r.superseded_date)
    ]
    if not applicable:
        return None
    return max(applicable, key=lambda r: r.effective_date)
