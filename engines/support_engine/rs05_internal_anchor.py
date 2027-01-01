"""RS-05 stage-1 internal anchor: closed predicates and content digest.

Integration contract v0.1 section 6.4-6.6.  This is deliberately not a
general formal-history admission path: one fixed internal snapshot, two
record sources, no CMD effect, no seed provenance.  Measured 33/4 counts
are loader/acceptance assertions and are not hardcoded here.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import re
from typing import Any, Mapping, Sequence

import jcs

ANCHOR_DOMAIN = "REGISTRY_LIVE_IDENTITY"
ANCHOR_SNAPSHOT_VERSION = "rs05-registry-live-20261203-dblive001-internal-v1"
ANCHOR_TRADE_DATE = date(2026, 12, 3)
ANCHOR_CUTOFF_AT = datetime(2026, 12, 3, 23, 59, 59, tzinfo=timezone(timedelta(hours=8)))
ANCHOR_BASIS = "OWNER_ATTESTED_DB_LIVE_001_CURRENT_READ"
ANCHOR_ATTESTATION_ID = "DB-LIVE-001-20261126153924"
LIVE_RECORD_SOURCE = "OWNER_ATTESTED_DB_LIVE_001_INITIALIZATION"
REGISTRY_RECORD_SOURCE = "MAINLINE_REGISTRY_CONFIRMED"
ANCHOR_DIGEST_SCHEMA_VERSION = "RS05-INTERNAL-ANCHOR-DIGEST-v1"

ANCHOR_RECORD_KEYS = frozenset({
    "mainline_id", "root_id", "mainline_name", "identity_status", "is_live",
    "record_source", "is_confirmed", "is_cmd_effective", "cmd_applied_at",
    "attestation_id", "attested_at", "member_set_sha256", "valid_from", "valid_to",
})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def member_set_sha256(mainline_ids: Sequence[str]) -> str:
    """Section 6.3: unique, string-sorted, single-LF, UTF-8, SHA-256."""
    return hashlib.sha256("\n".join(sorted(set(mainline_ids))).encode("utf-8")).hexdigest()


def aware_moment(value: Any) -> datetime | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00") if value.endswith("Z") else value)
        except ValueError:
            return None
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        return None
    return value


def pure_date(value: Any) -> date | None:
    """A date object (not datetime), or strict YYYY-MM-DD JSON string."""
    if type(value) is date:
        return value
    if isinstance(value, str) and _ISO_DATE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_internal_anchor_row(
    row: Mapping[str, Any],
    *,
    expected_trade_date: date | None = None,
    expected_cutoff_at: datetime | None = None,
    expected_snapshot_version: str | None = None,
) -> str | None:
    """Return one violation message, or None.  Any violation blocks all."""
    exp_date = ANCHOR_TRADE_DATE if expected_trade_date is None else expected_trade_date
    exp_cutoff = ANCHOR_CUTOFF_AT if expected_cutoff_at is None else expected_cutoff_at
    exp_version = ANCHOR_SNAPSHOT_VERSION if expected_snapshot_version is None else expected_snapshot_version
    expected = {
        "snapshot_domain": ANCHOR_DOMAIN,
        "snapshot_version": exp_version,
        "trade_date": exp_date,
        "snapshot_as_of_basis": ANCHOR_BASIS,
        "coverage_status": "VERIFIED",
    }
    for key, value in expected.items():
        if row.get(key) != value:
            return f"{key} must be {value!r}, got {row.get(key)!r}"
    cutoff = aware_moment(row.get("cutoff_at"))
    if cutoff is None or cutoff != exp_cutoff:
        return f"cutoff_at must be the unique aware F-10 cutoff, got {row.get('cutoff_at')!r}"
    if row.get("contains_same_day_t_cmd_changes") is not False:
        return "contains_same_day_t_cmd_changes must be exact False"
    if row.get("is_verified_legal_empty") is not False:
        return "is_verified_legal_empty must be exact False"
    if row.get("seed_provenance") is not None:
        return "seed_provenance must be None"
    if row.get("isolated_unconfirmed_candidates") not in ([], ()):
        return "isolated_unconfirmed_candidates must be []"
    if row.get("candidate_channel_status") is not None:
        return "candidate_channel_status must be None"
    records = row.get("records")
    if not isinstance(records, (list, tuple)) or not records:
        return "records must be a non-empty list/tuple"

    seen: set[str] = set()
    live: list[Mapping[str, Any]] = []
    for index, record in enumerate(records):
        where = f"records[{index}]"
        if not isinstance(record, dict):
            return f"{where} must be a plain dict"
        if set(record) != ANCHOR_RECORD_KEYS:
            return (f"{where} keys must be exactly section 6.4; "
                    f"missing={sorted(ANCHOR_RECORD_KEYS-set(record))}, extra={sorted(set(record)-ANCHOR_RECORD_KEYS)}")
        for key in ("mainline_id", "root_id", "mainline_name"):
            if not _nonempty(record[key]):
                return f"{where}.{key} must be a non-empty string"
        if record["mainline_id"] in seen:
            return f"mainline_id {record['mainline_id']!r} is not unique"
        seen.add(record["mainline_id"])
        if record["identity_status"] != "confirmed":
            return f"{where}.identity_status must be confirmed"
        if record["is_confirmed"] is not True:
            return f"{where}.is_confirmed must be exact True"
        if record["is_cmd_effective"] is not False:
            return f"{where}.is_cmd_effective must be exact False"
        if record["cmd_applied_at"] is not None:
            return f"{where}.cmd_applied_at must be None"
        if type(record["is_live"]) is not bool:
            return f"{where}.is_live must be exact bool"
        valid_from = pure_date(record["valid_from"])
        if valid_from is None:
            return f"{where}.valid_from must be a pure date / YYYY-MM-DD"
        if record["valid_to"] is not None:
            valid_to = pure_date(record["valid_to"])
            if valid_to is None:
                return f"{where}.valid_to must be a pure date / YYYY-MM-DD or None"
            if valid_from > valid_to:
                return f"{where}.valid_from must be <= valid_to"
        credentials = (record["attestation_id"], record["attested_at"], record["member_set_sha256"])
        if record["is_live"]:
            live.append(record)
            if record["record_source"] != LIVE_RECORD_SOURCE:
                return f"{where} Live record_source must be {LIVE_RECORD_SOURCE}"
            if record["attestation_id"] != ANCHOR_ATTESTATION_ID:
                return f"{where}.attestation_id must be {ANCHOR_ATTESTATION_ID}"
            attested = aware_moment(record["attested_at"])
            if attested is None:
                return f"{where}.attested_at must be aware"
            if attested > cutoff:
                return f"{where}.attested_at must be <= cutoff_at"
            if not isinstance(record["member_set_sha256"], str) or not _SHA256.fullmatch(record["member_set_sha256"]):
                return f"{where}.member_set_sha256 must be lowercase SHA-256"
        else:
            if record["record_source"] != REGISTRY_RECORD_SOURCE:
                return f"{where} non-Live record_source must be {REGISTRY_RECORD_SOURCE}"
            if credentials != (None, None, None):
                return f"{where} non-Live credentials must all be None"
    if not live:
        return "internal anchor must carry at least one credentialed Live record"
    triples = {
        (r["attestation_id"], aware_moment(r["attested_at"]).astimezone(timezone.utc), r["member_set_sha256"])
        for r in live
    }
    if len(triples) != 1:
        return "all Live credential triples must be exactly equal after UTC normalization"
    claimed = live[0]["member_set_sha256"]
    actual = member_set_sha256([r["mainline_id"] for r in live])
    if actual != claimed:
        return f"Live member_set_sha256 recomputation {actual} != credential {claimed}"
    return None


def _utc_literal(value: datetime) -> str:
    value = value.astimezone(timezone.utc)
    base = value.strftime("%Y-%m-%dT%H:%M:%S")
    return f"{base}.{value.microsecond:06d}Z" if value.microsecond else f"{base}Z"


def anchor_digest_preimage(row: Mapping[str, Any]) -> dict[str, Any]:
    """Plain-JSON business preimage; audit/produced fields are excluded."""
    records = []
    for record in sorted(row["records"], key=lambda r: r["mainline_id"]):
        item = dict(record)
        item["valid_from"] = pure_date(item["valid_from"]).isoformat()
        item["valid_to"] = None if item["valid_to"] is None else pure_date(item["valid_to"]).isoformat()
        item["attested_at"] = None if item["attested_at"] is None else _utc_literal(aware_moment(item["attested_at"]))
        records.append(item)
    trade_date = row["trade_date"]
    return {
        "domain": row["snapshot_domain"],
        "snapshot_version": row["snapshot_version"],
        "trade_date": trade_date.isoformat() if type(trade_date) is date else trade_date,
        "cutoff_at": _utc_literal(aware_moment(row["cutoff_at"])),
        "snapshot_as_of_basis": row["snapshot_as_of_basis"],
        "contains_same_day_t_cmd_changes": row["contains_same_day_t_cmd_changes"],
        "coverage_status": row["coverage_status"],
        "is_verified_legal_empty": row["is_verified_legal_empty"],
        "seed_provenance": row["seed_provenance"],
        "isolated_unconfirmed_candidates": list(row["isolated_unconfirmed_candidates"]),
        "candidate_channel_status": row["candidate_channel_status"],
        "records": records,
    }


def anchor_canonical_bytes(row: Mapping[str, Any]) -> bytes:
    return jcs.canonicalize(anchor_digest_preimage(row))


def compute_internal_anchor_digest(row: Mapping[str, Any]) -> str:
    return hashlib.sha256(anchor_canonical_bytes(row)).hexdigest()
