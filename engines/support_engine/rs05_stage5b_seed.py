"""RS-05 stage-5b narrow seed: closed specs, predicates and digests.

One package, one seed date (2026-12-04), one target date (2026-12-07),
six snapshots.  Registration #15 7723231357, approval 7723304990.
Pure code only: no SQL, no file reads, no environment switches.

D3/D9 approved by Mira #15 7723940078 (D1-D10):

- D3: ``LIVE_SCOPE`` members are the 2026-12-04 resolution, the four
  missing domestic-compute keys stay ``MISSING_REQUESTED_KEY`` / ``PARTIAL``,
  ``scope_members_verified`` is honestly ``False`` for that line, and
  snapshot ``VERIFIED`` means exact seed transcription only.
- D9: the digest preimage includes ``isolated_unconfirmed_candidates``,
  ``candidate_channel_status`` (``UNKNOWN`` for the role domain, None
  elsewhere) and per-domain ``audit_evidence``; the audit evidence
  lives in one whole-package audit record, not in snapshot rows.

D10 (7723940078): before six-digest confirmation temporary databases
verify load form / tampering / rollback / asset saving / other-schema
ST5 only; positive exact reads wait for confirmation and formal load,
and no schema prefix is relaxed.

``APPROVED_DIGESTS`` holds the exact six-digest set Mira confirmed in
#15 7724143401; production validation refuses any other digest.
There is deliberately no environment variable or parameter in the
production predicates that can bypass the isolated schema, the
principal map or the approved digests.  ``*_shape`` functions exist so
temporary-database probes can verify form and tampering before the
confirmation; the M12 read route never calls them without the
production checks.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import re
from typing import Any, Mapping, Sequence

import jcs

from core.contracts.m12 import SEED_PROVENANCE_R_A3_20261204
from core.contracts.rs05_seed import TemporaryRoleSidecarEntry
from engines.support_engine.rs05_internal_anchor import (
    ANCHOR_RECORD_KEYS, aware_moment, member_set_sha256, pure_date,
)

PACKAGE_ID = "AP_STAGE5B_R_A3_SEED_20261204_FOR_20261207_V1"
SEED_DATE = date(2026, 12, 4)
TARGET_DATE = date(2026, 12, 7)
_TZ8 = timezone(timedelta(hours=8))
SNAPSHOT_CUTOFF_AT = datetime(2026, 12, 4, 23, 59, 59, tzinfo=_TZ8)
REQUEST_CUTOFF_AT = datetime(2026, 12, 7, 23, 59, 59, tzinfo=_TZ8)
ISOLATED_SCHEMA = "e2e_20261207_stage5b_seed_internal_r2"
# Formal seed target: the M12 formal-history tables live in public on
# alphapilot_m12 (PUBLIC_PREEXISTING).  Whitelist is exactly these two
# schemas; digest and principal gates are unchanged (narrow first
# order, Tony 2026-12-28).
FORMAL_SCHEMA = "public"
SEED_SCHEMA_WHITELIST = frozenset({ISOLATED_SCHEMA, FORMAL_SCHEMA})
DIGEST_SCHEMA = "RS05-R-A3-SEED-DIGEST-v1"
SEED_PROVENANCE = SEED_PROVENANCE_R_A3_20261204
ATTESTATION_ID = "DB-LIVE-001-20261126153924"
SEMICONDUCTOR_RECAP_ID = "ml_9013944_recap"
LIVE_MAINLINE_IDS = (
    "ml_9013933_202605", "ml_9014001_202606",
    "ml_9014636_202605", "ml_存储芯片_202605")
BIG_YANG_24 = (
    "603960", "000158", "002281", "603608", "000034", "000062", "002025",
    "002222", "002272", "002642", "002708", "002897", "002916", "003029",
    "003040", "600186", "600246", "600498", "600797", "603203", "603256",
    "603500", "603955", "605376")

# Filled only by the post-confirmation change: six literals plus the
# #15 confirmation comment reference.  Empty/None means unconfirmed.
# Mira #15 7724143401 confirmed this exact set (registration 7724033355).
APPROVED_DIGESTS: Mapping[str, str] = {
    "REGISTRY_LIVE_IDENTITY": "03dac99dd5c0c80f3b8a214bd94055baa4137c10140c95421748ba615cde4d83",
    "LIVE_SCOPE": "54c5a80ea10485cbb97ff495b456f7f6d12e321a3facc5fb9b17456f5fa8062d",
    "PRIOR_ROLE_T_MINUS_1": "f7a185552b2d371423560644647ca7ab1c516f8f34545e1f78ac6dac11b67299",
    "ACTIVE_POOL_T_MINUS_1": "903f0d7394715b03f887fbd038b9d30fe3082ac2b389b4307c64baab41ba460c",
    "OBSERVATION_POOL_T_MINUS_1": "635e9b5ca7edfd1148a39098dc7efed67b35d9d9b4f70aa31b7355c8963cf215",
    "FORMAL_FADE_CMD": "f9cef9eb89c11357e06c09e2e2b264837609b9f8fd854eb683026e5483cdeaf9",
}
CONFIRMED_DIGEST_REF: str | None = "#15 7724143401"

# Registration source pins: 5432 four tables (Asia/Shanghai, short-key
# combined preimage) plus the seven pinned seed files.  Sorted by
# source_id; the same list binds all six domains to the whole package.
SOURCE_SHA256: tuple[dict[str, str], ...] = tuple(sorted((
    {"source_id": "5432_registry",
     "sha256": "031a17f2e9fac655b65cb27d67c992a9a57dc0405b37cafb1646aa9dbff976b6"},
    {"source_id": "5432_registry_confirmed",
     "sha256": "b9b91d5248d2fd12cc750cc192867fb9aa8ee72470e12b70da344441209f64b8"},
    {"source_id": "5432_live",
     "sha256": "44585149f4a35aca78fdbc95f049b71c56a253eda3cfb25fcee51169f8f034d6"},
    {"source_id": "5432_attestation",
     "sha256": "218c1337ccc5fe45b57a6e36f5e1f0480f22022b74ad7e64a8ae0fcf961c7c8f"},
    {"source_id": "5432_scope",
     "sha256": "c6412448de189e61c4dc73fdd3a04718357126cea68804146e3bb3331502c1ec"},
    {"source_id": "5432_combined",
     "sha256": "7dff33f260224ff2e9f8004c345059dc06e6db124e50670f2b46a87cfbc21f0a"},
    {"source_id": "seed_file_pool_ledger",
     "sha256": "5214345aa2b57cc22cb8da1ddc08f4802c973763d371af284d975d618055002b"},
    {"source_id": "seed_file_pool_state",
     "sha256": "fdc248a899c6786d76143dfec46e79bde552e9feb09483e111053e9cf9b840b6"},
    {"source_id": "seed_file_pool_view",
     "sha256": "087c086139dcfd0162dde9d0b90329c7f44ca1a2cf4b5b137c78dfc3bf7f42fd"},
    {"source_id": "seed_file_strong",
     "sha256": "acbb390f58fe1aea9da9f2f8fc5283776ce8d79fc21626624ebd7af1ae0a19ce"},
    {"source_id": "seed_file_independent",
     "sha256": "c544f367bb224689a2be4bd43e43be5ae691026a22d9f4488b4953e677167242"},
    {"source_id": "seed_file_identity_facts",
     "sha256": "210c4eb57b5ccb7851d7b1dea5f64385185633bc640339e33ecf517c0d2ca448"},
    {"source_id": "seed_file_mainlines_strong",
     "sha256": "bcf853a54cc407cd9b3f35dfb684bcd445ade9081c12da5ea408b33cb61418a7"},
), key=lambda item: item["source_id"]))


@dataclass(frozen=True)
class SeedSnapshotSpec:
    domain: str
    version: str
    basis: str
    coverage_status: str
    candidate_channel_status: str | None
    authorized_principals: tuple[str, ...]
    record_count: int


def _spec(domain, version, basis, coverage, candidate, principals, count):
    return SeedSnapshotSpec(domain, version, basis, coverage, candidate,
                            principals, count)


SEED_SPECS: Mapping[str, SeedSnapshotSpec] = {
    spec.domain: spec for spec in (
        _spec("REGISTRY_LIVE_IDENTITY",
              "rs05-r-a3-20261204-for-20261207-registry-live-identity-v1",
              "R_A3_OWNER_ATTESTED_DB_LIVE_001_CURRENT_READ", "VERIFIED",
              None, ("M09", "M10", "M11"), 33),
        _spec("LIVE_SCOPE",
              "rs05-r-a3-20261204-for-20261207-live-scope-v1",
              "R_A3_DB_LIVE_001_SCOPE_WITH_SEED_OVERLAY", "VERIFIED",
              None, ("M09", "M10", "M11"), 4),
        _spec("PRIOR_ROLE_T_MINUS_1",
              "rs05-r-a3-20261204-for-20261207-prior-role-t-minus-1-v1",
              "T_MINUS_1_PRIOR_ANCHOR", "VERIFIED",
              "UNKNOWN", ("M10", "M11"), 4),
        _spec("ACTIVE_POOL_T_MINUS_1",
              "rs05-r-a3-20261204-for-20261207-active-pool-t-minus-1-v1",
              "T_MINUS_1_POOL_BASELINE", "VERIFIED",
              None, ("M11",), 149),
        _spec("OBSERVATION_POOL_T_MINUS_1",
              "rs05-r-a3-20261204-for-20261207-observation-pool-t-minus-1-v1",
              "T_MINUS_1_POOL_BASELINE", "VERIFIED",
              None, ("M11",), 149),
        _spec("FORMAL_FADE_CMD",
              "rs05-r-a3-20261204-for-20261207-formal-fade-coverage-unknown-v1",
              "R_A3_FORMAL_FADE_COVERAGE_UNKNOWN", "UNKNOWN",
              None, ("M11",), 0),
    )}
SEED_DOMAIN_ORDER = tuple(SEED_SPECS)
AUTHORIZED_DOMAINS_BY_PRINCIPAL: Mapping[str, tuple[str, ...]] = {
    principal: tuple(d for d in SEED_DOMAIN_ORDER
                     if principal in SEED_SPECS[d].authorized_principals)
    for principal in ("M09", "M10", "M11")}

SNAPSHOT_ROW_KEYS = frozenset({
    "snapshot_domain", "snapshot_version", "trade_date", "cutoff_at",
    "snapshot_as_of_basis", "contains_same_day_t_cmd_changes",
    "coverage_status", "is_verified_legal_empty", "seed_provenance",
    "records", "isolated_unconfirmed_candidates",
    "candidate_channel_status", "content_digest"})
SCOPE_RECORD_KEYS = frozenset({
    "mainline_id", "mainline_name", "root_id", "is_live_existing",
    "scope_version", "scope_version_no", "scope_valid_from",
    "scope_valid_to_excl", "anchor_key", "branch_keys", "related_keys",
    "excluded_keys", "subject_keys", "scope_source",
    "scope_source_review_id", "scope_operator", "scope_created_at",
    "member_resolution", "formal_members", "formal_member_stock_ids",
    "member_overrides", "effective_seed_members", "member_stock_ids",
    "scope_members_verified", "record_source", "is_confirmed",
    "is_cmd_effective", "cmd_applied_at"})
ROLE_RECORD_KEYS = frozenset({
    "mainline_id", "mainline_name", "root_id", "role_presence_state",
    "identity_status_original", "formal_leader_anchor_state",
    "formal_zhongjun_anchor_state", "active_formal_roles",
    "revoked_formal_roles", "temporary_role_sidecar",
    "ended_temporary_records", "record_source", "is_confirmed",
    "is_cmd_effective", "cmd_applied_at"})
POOL_RECORD_KEYS = frozenset({
    "stock_id", "domain_type", "domain_id", "path_id", "stock_code",
    "stock_name", "event_key", "entry_path_original",
    "admitted_trade_date", "trigger_date", "boards_on_trigger", "clock",
    "big_yang_agent_review", "origin_attribution", "record_source",
    "is_confirmed", "is_effective", "is_cmd_effective", "cmd_applied_at",
    "source_state_record", "source_ledger_entry",
    "source_pool_view_record"})
RECORD_KEYS_BY_DOMAIN = {
    "REGISTRY_LIVE_IDENTITY": ANCHOR_RECORD_KEYS,
    "LIVE_SCOPE": SCOPE_RECORD_KEYS,
    "PRIOR_ROLE_T_MINUS_1": ROLE_RECORD_KEYS,
    "ACTIVE_POOL_T_MINUS_1": POOL_RECORD_KEYS,
    "OBSERVATION_POOL_T_MINUS_1": POOL_RECORD_KEYS,
    "FORMAL_FADE_CMD": frozenset(),
}
AUDIT_KEYS_BY_DOMAIN = {
    "REGISTRY_LIVE_IDENTITY": frozenset({
        "attestation", "registry_total", "confirmed", "live",
        "void_duplicate_ids", "scope_rows_total"}),
    "LIVE_SCOPE": frozenset({"member_resolution_note", "summary"}),
    "PRIOR_ROLE_T_MINUS_1": frozenset({"identity_facts_meta"}),
    "ACTIVE_POOL_T_MINUS_1": frozenset({
        "big_yang_24_stock_codes", "big_yang_exited_not_in_pool",
        "exits_20261204", "mainline_strong_history_all_exited",
        "independent_20261204", "pool_state_meta"}),
    "FORMAL_FADE_CMD": frozenset({
        "status", "live_mainline_ids", "formal_fade_record_refs", "note"}),
}
AUDIT_KEYS_BY_DOMAIN["OBSERVATION_POOL_T_MINUS_1"] = \
    AUDIT_KEYS_BY_DOMAIN["ACTIVE_POOL_T_MINUS_1"]

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_STOCK_ID = re.compile(r"^[0-9]{6}\.(SH|SZ|BJ)$")
# D3 approved (7723940078): the measured 2026-12-04 missing keys, exact set.
_SCOPE_MISSING_KEYS = {
    "ml_9013933_202605": frozenset({"9055669", "9057052", "9055379", "9055668"})}
_SCOPE_OVERRIDES = {
    "ml_9013933_202605": (("000158", ("2026-12-01",)),),
    "ml_9014001_202606": (("600601", ("2026-12-03", "2026-12-04")),),
}
# (stock_code, role_original, temporary_role_type); second leader stays
# second leader, never zhongjun.
_ROLE_SIDECAR = {
    "ml_9013933_202605": (("002261", "龙头", "TEMPORARY_LEADER"),
                          ("000158", "龙二", "TEMPORARY_SECOND_LEADER")),
    "ml_9014636_202605": (("603030", "龙头", "TEMPORARY_LEADER"),),
}


@dataclass(frozen=True)
class SeedSnapshot:
    row: dict[str, Any]
    audit_evidence: dict[str, Any]


def seed_spec_for(domain: Any, version: Any) -> SeedSnapshotSpec | None:
    spec = SEED_SPECS.get(domain) if isinstance(domain, str) else None
    return spec if spec is not None and spec.version == version else None


def _utc_literal(value: datetime) -> str:
    value = value.astimezone(timezone.utc)
    base = value.strftime("%Y-%m-%dT%H:%M:%S")
    return f"{base}.{value.microsecond:06d}Z" if value.microsecond else f"{base}Z"


def seed_digest_preimage(row: Mapping[str, Any],
                         audit_evidence: Mapping[str, Any]) -> dict[str, Any]:
    """D9 approved (7723940078) preimage; digest/run/wall-clock/schema excluded."""
    trade_date = pure_date(row["trade_date"])
    cutoff = aware_moment(row["cutoff_at"])
    if trade_date is None or cutoff is None:
        raise ValueError("seed row trade_date/cutoff_at not normalizable")
    return {
        "digest_schema_version": DIGEST_SCHEMA,
        "package_id": PACKAGE_ID,
        "seed_date": SEED_DATE.isoformat(),
        "target_date": TARGET_DATE.isoformat(),
        "domain": row["snapshot_domain"],
        "snapshot_version": row["snapshot_version"],
        "trade_date": trade_date.isoformat(),
        "cutoff_at": _utc_literal(cutoff),
        "snapshot_as_of_basis": row["snapshot_as_of_basis"],
        "contains_same_day_t_cmd_changes":
            row["contains_same_day_t_cmd_changes"],
        "coverage_status": row["coverage_status"],
        "is_verified_legal_empty": row["is_verified_legal_empty"],
        "seed_provenance": row["seed_provenance"],
        "isolated_unconfirmed_candidates":
            list(row["isolated_unconfirmed_candidates"]),
        "candidate_channel_status": row["candidate_channel_status"],
        "records": list(row["records"]),
        "source_sha256": [dict(item) for item in SOURCE_SHA256],
        "audit_evidence": dict(audit_evidence),
    }


def compute_seed_digest(row: Mapping[str, Any],
                        audit_evidence: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        jcs.canonicalize(seed_digest_preimage(row, audit_evidence))).hexdigest()


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _cmd_off(record: Mapping[str, Any], where: str) -> str | None:
    if record.get("is_cmd_effective") is not False:
        return f"{where}.is_cmd_effective must be exact False"
    if record.get("cmd_applied_at") is not None:
        return f"{where}.cmd_applied_at must be None"
    return None


def _stock_id_ok(code: Any, stock_id: Any) -> bool:
    return (isinstance(code, str) and isinstance(stock_id, str)
            and _STOCK_ID.fullmatch(stock_id) is not None
            and stock_id[:6] == code)


def _validate_identity(records, audit) -> str | None:
    ids = [r["mainline_id"] for r in records]
    if ids != sorted(ids) or len(set(ids)) != len(ids):
        return "identity mainline_id must be unique and sorted"
    if SEMICONDUCTOR_RECAP_ID in ids:
        return "semiconductor recap line must not enter the seed identity"
    live = []
    for r in records:
        where = f"identity[{r['mainline_id']}]"
        if not all(_nonempty(r[k]) for k in
                   ("mainline_id", "root_id", "mainline_name")):
            return f"{where} identity fields must be non-empty strings"
        if r["identity_status"] != "confirmed" or r["is_confirmed"] is not True:
            return f"{where} must be confirmed"
        if type(r["is_live"]) is not bool:
            return f"{where}.is_live must be exact bool"
        violation = _cmd_off(r, where)
        if violation:
            return violation
        if r["is_live"]:
            live.append(r)
            if (r["record_source"] != "OWNER_ATTESTED_DB_LIVE_001_INITIALIZATION"
                    or r["attestation_id"] != ATTESTATION_ID
                    or aware_moment(r["attested_at"]) is None
                    or not _SHA256.fullmatch(str(r["member_set_sha256"]))):
                return f"{where} Live credential shape"
        elif (r["record_source"] != "MAINLINE_REGISTRY_CONFIRMED"
              or (r["attestation_id"], r["attested_at"],
                  r["member_set_sha256"]) != (None, None, None)):
            return f"{where} non-Live shape"
    if tuple(r["mainline_id"] for r in live) != LIVE_MAINLINE_IDS:
        return "Live set must be exactly the four attested mainlines"
    if len({(r["attestation_id"], r["attested_at"], r["member_set_sha256"])
            for r in live}) != 1:
        return "Live credential triples must be equal"
    if member_set_sha256(LIVE_MAINLINE_IDS) != live[0]["member_set_sha256"]:
        return "Live member_set_sha256 recomputation mismatch"
    att = audit["attestation"]
    if (audit["registry_total"], audit["confirmed"], audit["live"],
            audit["scope_rows_total"]) != (36, 33, 4, 35):
        return "identity audit counts must be 36/33/4/35"
    if (not isinstance(att, dict) or att.get("attestation_id") != ATTESTATION_ID
            or att.get("superseded_at") is not None
            or sorted(att.get("member_mainline_ids") or ()) != list(LIVE_MAINLINE_IDS)
            or len(audit["void_duplicate_ids"]) != 3):
        return "identity audit attestation shape"
    return None


def _validate_scope(records, audit) -> str | None:
    if tuple(r["mainline_id"] for r in records) != LIVE_MAINLINE_IDS:
        return "scope mainlines must be exactly the Live set, sorted"
    for r in records:
        mid, where = r["mainline_id"], f"scope[{r['mainline_id']}]"
        violation = _cmd_off(r, where)
        if violation:
            return violation
        if (r["is_live_existing"] is not True or r["is_confirmed"] is not True
                or r["scope_version_no"] != 1 or r["scope_version"] != "v1"
                or r["record_source"]
                != "R_A3_DB_LIVE_001_SCOPE_WITH_SEED_OVERLAY"):
            return f"{where} scope identity shape"
        if list(r["subject_keys"]) != ([r["anchor_key"]] + list(r["branch_keys"])
                                       + list(r["related_keys"])):
            return f"{where}.subject_keys must be anchor+branch+related"
        resolution = r["member_resolution"]
        if (not isinstance(resolution, dict)
                or resolution.get("trade_date") != SEED_DATE.isoformat()
                or [k.get("subject_key") for k in resolution.get("keys") or ()]
                != list(r["subject_keys"])):
            return f"{where}.member_resolution must be the 2026-12-04 keys"
        missing = frozenset(k["subject_key"] for k in resolution["keys"]
                            if k.get("status") == "MISSING_REQUESTED_KEY")
        if missing != _SCOPE_MISSING_KEYS.get(mid, frozenset()):
            return f"{where} missing keys {sorted(missing)} (D3 approved 7723940078)"
        if any(k.get("status") not in ("PRESENT", "MISSING_REQUESTED_KEY")
               for k in resolution["keys"]):
            return f"{where} key status outside the closed set"
        # D3 approved (7723940078): PARTIAL/False stays honest, never upgraded.
        if (resolution.get("status") != ("PARTIAL" if missing else "OK")
                or r["scope_members_verified"] is not (not missing)):
            return f"{where} resolution status / scope_members_verified"
        formal_codes = {c for k in resolution["keys"]
                        for c in k.get("member_stock_codes") or ()}
        if ({m["stock_code"] for m in r["formal_members"]} != formal_codes
                or list(r["formal_member_stock_ids"])
                != sorted(m["stock_id"] for m in r["formal_members"])
                or not all(_stock_id_ok(m["stock_code"], m["stock_id"])
                           for m in r["formal_members"])):
            return f"{where} formal members must recompute from key rows"
        overrides = tuple((o["stock_code"], tuple(o["ruling_dates"]))
                          for o in r["member_overrides"])
        if overrides != _SCOPE_OVERRIDES.get(mid, ()):
            return f"{where} overrides must be the registered overlay only"
        for o in r["member_overrides"]:
            if (o["already_in_formal_scope"] is not False
                    or o["stock_code"] in formal_codes
                    or not _stock_id_ok(o["stock_code"], o["stock_id"])
                    or o["source_file_sha256"] != dict(
                        (i["source_id"], i["sha256"]) for i in SOURCE_SHA256
                    )["seed_file_mainlines_strong"]):
                return f"{where} override must not overwrite formal scope"
        effective = {m["stock_code"]: m for m in r["effective_seed_members"]}
        if (set(effective) != formal_codes | {o["stock_code"]
                                              for o in r["member_overrides"]}
                or list(r["member_stock_ids"])
                != sorted(m["stock_id"] for m in effective.values())
                or any(effective[c]["origin"] != "FORMAL_SCOPE"
                       for c in formal_codes)
                or any(effective[o["stock_code"]]["origin"] != "SEED_OVERRIDE"
                       for o in r["member_overrides"])):
            return f"{where} effective set must recompute formal+overrides"
    if set(audit["summary"]) != set(LIVE_MAINLINE_IDS):
        return "scope audit summary must cover exactly the Live set"
    return None


def _validate_role(records, audit) -> str | None:
    if tuple(r["mainline_id"] for r in records) != LIVE_MAINLINE_IDS:
        return "role mainlines must be exactly the Live set, sorted"
    for r in records:
        mid, where = r["mainline_id"], f"role[{r['mainline_id']}]"
        violation = _cmd_off(r, where)
        if violation:
            return violation
        expected = _ROLE_SIDECAR.get(mid, ())
        if (r["formal_leader_anchor_state"] != "IDENTITY_UNKNOWN"
                or r["formal_zhongjun_anchor_state"] != "IDENTITY_UNKNOWN"
                or r["active_formal_roles"] != []
                or r["revoked_formal_roles"] != []
                or r["is_confirmed"] is not False
                or r["role_presence_state"]
                != ("TEMPORARY_PRESENT" if expected else "IDENTITY_UNKNOWN")):
            return f"{where} formal slots must stay UNKNOWN/empty"
        sidecar = tuple((s["stock_code"], s["role_original"],
                         s["temporary_role_type"])
                        for s in r["temporary_role_sidecar"])
        if sidecar != expected:
            return f"{where} temporary sidecar must be the registered records"
        for s in r["temporary_role_sidecar"]:
            if (s["confirmed_at"] is not None
                    or s["anchor_kind"] != "TEMPORARY_OWNER_CONFIRMATION"
                    or not _stock_id_ok(s["stock_code"], s["stock_id"])
                    or _cmd_off(s, where)):
                return f"{where} sidecar record must stay temporary, no CMD/time"
        ended = [e["stock_code"] for e in r["ended_temporary_records"]]
        if ended != (["002685"] if mid == "ml_9013933_202605" else []):
            return f"{where} ended temporary records"
        if any(_cmd_off(e, where) for e in r["ended_temporary_records"]):
            return f"{where} ended record CMD shape"
    return None


def _validate_pool(records, audit) -> str | None:
    keys = [(r["stock_id"], r["domain_type"], r["domain_id"], r["path_id"])
            for r in records]
    if keys != sorted(keys) or len(set(keys)) != len(keys):
        return "pool qualification keys must be unique (no exact dup) and sorted"
    if len({r["event_key"] for r in records}) != len(records):
        return "pool event_key must be unique"
    for r in records:
        where = f"pool[{r['stock_code']}]"
        violation = _cmd_off(r, where)
        if violation:
            return violation
        admitted = pure_date(r["admitted_trade_date"])
        if ((r["domain_type"], r["domain_id"], r["path_id"])
                != ("INDEPENDENT_TWO_BOARD", "INDEPENDENT_TWO_BOARD",
                    "PATH_INDEPENDENT_TWO_BOARD")
                or r["entry_path_original"] != "independent_leader"
                or r["is_confirmed"] is not False
                or r["is_effective"] is not False
                or not _stock_id_ok(r["stock_code"], r["stock_id"])
                or admitted is None or admitted > SEED_DATE
                or r["trigger_date"] != r["admitted_trade_date"]):
            return f"{where} independent seed qualification shape"
        review = r["big_yang_agent_review"]
        if (review.get("threshold_status") != "P_UNRULED"
                or review.get("clock_reset_applied") is not False
                or review.get("strong_again_confirmed") is not False):
            return f"{where} big-yang review must stay unruled, no clock reset"
        if (r["source_state_record"].get("event_key") != r["event_key"]
                or r["source_ledger_entry"].get("event_key") != r["event_key"]
                or r["source_state_record"].get("current_membership_status")
                != "IN_POOL"):
            return f"{where} source records must bind the same event"
    if {r["stock_code"] for r in records} & {"603960", "603955"}:
        return "603960/603955 exited on MA10 and must not return to the pool"
    if (tuple(audit["big_yang_24_stock_codes"]) != BIG_YANG_24
            or {x["stock_code"] for x in audit["big_yang_exited_not_in_pool"]}
            != {"603960", "603955"}
            or len(audit["exits_20261204"]) != 16
            or len(audit["mainline_strong_history_all_exited"]) != 23):
        return "pool audit must carry 24 big-yang / 16 exits / 23 mainline-exited"
    in_pool_big = {r["stock_code"] for r in records
                   if r["big_yang_agent_review"].get("candidates")}
    if in_pool_big != set(BIG_YANG_24) - {"603960", "603955"}:
        return "exactly the 22 in-pool big-yang reviews must be in records"
    return None


def _validate_fade(records, audit) -> str | None:
    if records:
        return "formal fade seed records must be empty"
    if (audit["status"] != "UNKNOWN"
            or list(audit["live_mainline_ids"]) != list(LIVE_MAINLINE_IDS)
            or audit["formal_fade_record_refs"] != []):
        return "formal fade audit must be UNKNOWN with no CMD evidence"
    return None


_DOMAIN_VALIDATORS = {
    "REGISTRY_LIVE_IDENTITY": _validate_identity,
    "LIVE_SCOPE": _validate_scope,
    "PRIOR_ROLE_T_MINUS_1": _validate_role,
    "ACTIVE_POOL_T_MINUS_1": _validate_pool,
    "OBSERVATION_POOL_T_MINUS_1": _validate_pool,
    "FORMAL_FADE_CMD": _validate_fade,
}


def validate_seed_row_shape(row: Mapping[str, Any],
                            audit_evidence: Mapping[str, Any], *,
                            require_approved_digest: bool = True) -> str | None:
    """Closed form + digest recomputation; one violation blocks all."""
    if not isinstance(row, Mapping) or set(row) != SNAPSHOT_ROW_KEYS:
        return "snapshot row keys must be exactly the 13 stored columns"
    spec = seed_spec_for(row.get("snapshot_domain"), row.get("snapshot_version"))
    if spec is None:
        return "domain+version outside the closed six-snapshot set"
    if pure_date(row["trade_date"]) != TARGET_DATE:
        return "trade_date must be the target date 2026-12-07"
    cutoff = aware_moment(row["cutoff_at"])
    if cutoff is None or cutoff != SNAPSHOT_CUTOFF_AT:
        return "cutoff_at must be 2026-12-04T23:59:59+08:00 (aware)"
    if row["snapshot_as_of_basis"] != spec.basis:
        return "snapshot_as_of_basis mismatch"
    if row["contains_same_day_t_cmd_changes"] is not False:
        return "contains_same_day_t_cmd_changes must be exact False"
    if row["coverage_status"] != spec.coverage_status:
        return "coverage_status mismatch"
    if row["is_verified_legal_empty"] is not False:
        return "is_verified_legal_empty must be exact False (fade is not legal-empty)"
    if row["seed_provenance"] != SEED_PROVENANCE:
        return "seed_provenance mismatch"
    isolated = row["isolated_unconfirmed_candidates"]
    if not isinstance(isolated, (list, tuple)) or list(isolated) != []:
        return "isolated_unconfirmed_candidates must be []"
    if row["candidate_channel_status"] != spec.candidate_channel_status:
        return "candidate_channel_status mismatch (D9 approved 7723940078)"
    records = row["records"]
    if not isinstance(records, (list, tuple)) or len(records) != spec.record_count:
        return f"records must hold exactly {spec.record_count} rows"
    for index, record in enumerate(records):
        if not isinstance(record, dict) \
                or set(record) != RECORD_KEYS_BY_DOMAIN[spec.domain]:
            return f"records[{index}] keys must be exactly the domain shape"
    if not isinstance(audit_evidence, Mapping) \
            or set(audit_evidence) != AUDIT_KEYS_BY_DOMAIN[spec.domain]:
        return "audit_evidence keys must be exactly the domain shape"
    violation = _DOMAIN_VALIDATORS[spec.domain](list(records), audit_evidence)
    if violation:
        return violation
    digest = row["content_digest"]
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        return "content_digest must be lowercase SHA-256"
    if compute_seed_digest(row, audit_evidence) != digest:
        return "content_digest recomputation mismatch"
    if require_approved_digest and APPROVED_DIGESTS.get(spec.domain) != digest:
        return "digest is not in the Mira-confirmed approved set"
    return None


def validate_seed_row(row: Mapping[str, Any],
                      audit_evidence: Mapping[str, Any], *,
                      schema: str, principal_id: str) -> str | None:
    """Production predicate: whitelist schema and principal, no bypass."""
    if schema not in SEED_SCHEMA_WHITELIST:
        return "schema must be a whitelist seed schema"
    spec = seed_spec_for(row.get("snapshot_domain"), row.get("snapshot_version")) \
        if isinstance(row, Mapping) else None
    if spec is None:
        return "domain+version outside the closed six-snapshot set"
    if principal_id not in spec.authorized_principals:
        return f"principal {principal_id!r} is not authorized for {spec.domain}"
    return validate_seed_row_shape(row, audit_evidence,
                                   require_approved_digest=True)


def validate_seed_package_shape(
        package: Mapping[str, SeedSnapshot], *,
        require_approved_digest: bool = True) -> str | None:
    if set(package) != set(SEED_DOMAIN_ORDER):
        return "package must hold exactly the six domains"
    for domain in SEED_DOMAIN_ORDER:
        snapshot = package[domain]
        if snapshot.row.get("snapshot_domain") != domain:
            return f"package[{domain}] row domain mismatch"
        violation = validate_seed_row_shape(
            snapshot.row, snapshot.audit_evidence,
            require_approved_digest=require_approved_digest)
        if violation:
            return f"{domain}: {violation}"
    live = list(LIVE_MAINLINE_IDS)
    identity = package["REGISTRY_LIVE_IDENTITY"].row["records"]
    if [r["mainline_id"] for r in identity if r["is_live"]] != live:
        return "cross-domain: identity Live set"
    for domain in ("LIVE_SCOPE", "PRIOR_ROLE_T_MINUS_1"):
        if [r["mainline_id"] for r in package[domain].row["records"]] != live:
            return f"cross-domain: {domain} mainlines != identity Live set"
    if list(package["FORMAL_FADE_CMD"].audit_evidence["live_mainline_ids"]) != live:
        return "cross-domain: fade Live set"
    active, observation = (package["ACTIVE_POOL_T_MINUS_1"],
                           package["OBSERVATION_POOL_T_MINUS_1"])
    if list(active.row["records"]) != list(observation.row["records"]) \
            or active.audit_evidence != observation.audit_evidence:
        return "cross-domain: ACTIVE and OBSERVATION pools must be field-equal"
    return None


def validate_seed_package(package: Mapping[str, SeedSnapshot], *,
                          schema: str) -> str | None:
    if schema not in SEED_SCHEMA_WHITELIST:
        return "schema must be a whitelist seed schema"
    return validate_seed_package_shape(package, require_approved_digest=True)


def validate_seed_backup_readback(
        package: Mapping[str, SeedSnapshot], *, schema: str,
        audit_record: Any) -> str | None:
    """Backup readback gate: a restored seed package is accepted only
    if the whitelist schema, the approved digests and the whole-
    package audit record all re-validate together."""
    if schema not in SEED_SCHEMA_WHITELIST:
        return "schema must be a whitelist seed schema"
    if audit_record is None:
        return "seed package audit missing or wrong shape"
    violation = validate_seed_package(package, schema=schema)
    if violation is not None:
        return violation
    for domain in SEED_DOMAIN_ORDER:
        evidence, violation = audit_evidence_from_package_audit(
            audit_record, domain)
        if violation is not None:
            return f"{domain}: {violation}"
        if evidence != package[domain].audit_evidence:
            return f"{domain}: audit evidence readback mismatch"
        if (audit_record["domains"][domain]["content_digest"]
                != package[domain].row["content_digest"]):
            return f"{domain}: content digest readback mismatch"
    return None


def package_audit_record(package: Mapping[str, SeedSnapshot], *,
                         confirmed_digest_ref: str | None) -> dict[str, Any]:
    """Deterministic whole-package audit (D9 approved 7723940078; no wall clock)."""
    return {
        "package_id": PACKAGE_ID,
        "digest_schema_version": DIGEST_SCHEMA,
        "seed_date": SEED_DATE.isoformat(),
        "target_date": TARGET_DATE.isoformat(),
        "source_sha256": [dict(item) for item in SOURCE_SHA256],
        "confirmed_digest_ref": confirmed_digest_ref,
        "domains": {
            domain: {
                "snapshot_version": SEED_SPECS[domain].version,
                "content_digest": package[domain].row["content_digest"],
                "audit_evidence": package[domain].audit_evidence,
            } for domain in SEED_DOMAIN_ORDER},
    }


def audit_evidence_from_package_audit(
        record: Any, domain: str, *,
        require_confirmed_ref: bool = True) -> tuple[dict | None, str | None]:
    """Extract one domain's evidence only from an exact package audit."""
    if not isinstance(record, Mapping) or set(record) != {
            "package_id", "digest_schema_version", "seed_date", "target_date",
            "source_sha256", "confirmed_digest_ref", "domains"}:
        return None, "seed package audit missing or wrong shape"
    if (record["package_id"] != PACKAGE_ID
            or record["digest_schema_version"] != DIGEST_SCHEMA
            or record["seed_date"] != SEED_DATE.isoformat()
            or record["target_date"] != TARGET_DATE.isoformat()
            or list(record["source_sha256"]) != [dict(i) for i in SOURCE_SHA256]
            or set(record["domains"]) != set(SEED_DOMAIN_ORDER)):
        return None, "seed package audit identity/source pins mismatch"
    if require_confirmed_ref and (CONFIRMED_DIGEST_REF is None
                                  or record["confirmed_digest_ref"]
                                  != CONFIRMED_DIGEST_REF):
        return None, "seed package audit has no Mira-confirmed digest reference"
    for name in SEED_DOMAIN_ORDER:
        entry = record["domains"][name]
        if (not isinstance(entry, Mapping)
                or set(entry) != {"snapshot_version", "content_digest",
                                  "audit_evidence"}
                or entry["snapshot_version"] != SEED_SPECS[name].version
                or not _SHA256.fullmatch(str(entry["content_digest"]))):
            return None, f"seed package audit domain {name} shape"
    return dict(record["domains"][domain]["audit_evidence"]), None


class SeedVerifierRegistry:
    """Six exact (M12_RS05, digest schema, domain) routes, then frozen."""

    def __init__(self) -> None:
        self._routes: dict[tuple[str, str, str], str] = {}
        self._frozen = False

    def register(self, domain: str) -> None:
        route = ("M12_RS05", DIGEST_SCHEMA, domain)
        if self._frozen or domain not in SEED_SPECS or route in self._routes:
            raise ValueError(f"seed verifier route {route} refused")
        self._routes[route] = domain

    def freeze(self) -> "SeedVerifierRegistry":
        if set(self._routes.values()) != set(SEED_DOMAIN_ORDER):
            raise ValueError("seed verifier registry must hold all six domains")
        self._frozen = True
        return self

    @property
    def frozen(self) -> bool:
        return self._frozen

    def registered_routes(self) -> tuple[tuple[str, str, str], ...]:
        return tuple(sorted(self._routes))

    def verify(self, row: Mapping[str, Any], audit_evidence: Mapping[str, Any],
               *, schema: str, principal_id: str) -> str | None:
        route = ("M12_RS05", DIGEST_SCHEMA, row.get("snapshot_domain"))
        if not self._frozen or route not in self._routes:
            return "unregistered or unfrozen seed verifier route"
        return validate_seed_row(row, audit_evidence, schema=schema,
                                 principal_id=principal_id)


def stage5b_seed_verifiers() -> SeedVerifierRegistry:
    registry = SeedVerifierRegistry()
    for domain in SEED_DOMAIN_ORDER:
        registry.register(domain)
    return registry.freeze()


def role_sidecar_from_records(
        records: Sequence[Mapping[str, Any]], *,
        content_digest: str) -> tuple[TemporaryRoleSidecarEntry, ...]:
    """Evidence sidecar from an already validated role snapshot."""
    entries = []
    for record in records:
        leader = second = None
        refs = []
        for item in record["temporary_role_sidecar"]:
            refs.append(f"stage5b-seed-role:{record['mainline_id']}:"
                        f"{item['stock_id']}:{item['temporary_role_type']}")
            if item["temporary_role_type"] == "TEMPORARY_LEADER":
                leader = item["stock_id"]
            elif item["temporary_role_type"] == "TEMPORARY_SECOND_LEADER":
                second = item["stock_id"]
            else:
                raise ValueError("temporary role type outside the closed set")
        entries.append(TemporaryRoleSidecarEntry(
            mainline_id=record["mainline_id"],
            presence_state=record["role_presence_state"],
            temporary_leader_stock_id=leader,
            temporary_second_leader_stock_id=second,
            source_record_refs=tuple(refs),
            evidence_ref=(f"stage5b-seed-role-sidecar:{record['mainline_id']}:"
                          f"{content_digest}")))
    return tuple(entries)
