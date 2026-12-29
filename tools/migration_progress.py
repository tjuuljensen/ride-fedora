#!/usr/bin/env python3
"""
Purpose:
    Validate and report the scoped RIDE v2-to-v3 migration ledger.

Behavior:
    Compares the ledger with pinned workstation and server source inventories,
    then prints progress or checks and generates the Markdown report.

Compatibility:
    Python 3.11+; no third-party modules.

Usage:
    python3 tools/migration_progress.py [--summary|--json|--check|--write-docs|--version]

Inputs / environment:
    migration/outcomes.json, legacy source names, catalog, and evidence files.

Outputs / side effects:
    --write-docs updates only docs/migrations/progress.md; other modes are read-only.

Prerequisites:
    Python 3.11+ and repository files; may run from any directory.

Author:
    RIDE Fedora maintainers.

Based on:
    Local v2 migration inventory and pinned server source inventory.

Version:
    0.4.1 (VERSION; also exposed as __version__).

Changelog:
    0.4.1: Reject local VM artifacts as required repository evidence.
    0.4.0: Validate pinned migration evidence and generate the progress report.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

if __package__:
    from . import build_burndown as inventory
else:
    import build_burndown as inventory


ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "migration" / "outcomes.json"
REPORT = ROOT / "docs" / "migrations" / "progress.md"
SECURITY_LAB_INVENTORY = ROOT / "migration" / "security-lab-inventory.json"
VERSION = "0.4.1"
__version__ = VERSION
PROGRESS = {"unresolved", "assessed", "implemented", "operable", "supported", "resolved"}
DISPOSITIONS = {"review", "migrate", "replace", "retire", "private", "unsupported"}
RISK = {"low", "medium", "high"}
SAFETY_DOMAINS = {
    "data", "storage", "encryption", "security", "difficult-recovery",
    "system-update", "service-lifecycle", "network",
}
DEEP_SAFETY_DOMAINS = {"data", "storage", "encryption", "security", "difficult-recovery"}
DEEP_DOMAIN_CHECKS = {
    "data": {
        "private-output-boundary", "no-evidence-processing", "exact-output-preservation",
    },
    "storage": {
        "exact-configuration-recovery", "unrelated-entry-preservation",
        "active-or-mounted-refusal",
    },
    "encryption": {
        "keyfile-preservation", "encrypted-data-preservation", "boot-recovery",
    },
    "security": {
        "scoped-privilege", "conflict-refusal", "real-action", "reconnect",
        "exact-recovery", "unrelated-policy-preservation",
    },
}
KEY = re.compile(r"^(workstation|server):(action|package|setting)\.[A-Za-z0-9_]+$")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def source_groups() -> dict[str, list[str]]:
    workstation = inventory.function_names(ROOT / "lib-fedora.sh")
    server = read_json(ROOT / "migration" / "server-inventory.json")["functions"]
    if len(set(workstation)) != len(workstation) or len(set(server)) != len(server):
        raise ValueError("duplicate v2 source function")
    result = {}
    for source, names, excluded in (
        ("workstation", workstation, inventory.WORKSTATION_OUT_OF_SCOPE),
        ("server", server, inventory.SERVER_OUT_OF_SCOPE),
    ):
        if not excluded <= set(names):
            raise ValueError(f"{source} exclusion missing from source inventory")
        for key, functions in inventory.groups([name for name in names if name not in excluded]):
            result[f"{source}:{key}"] = functions
    if len(result) != 185:
        raise ValueError(f"expected 185 scoped outcomes, found {len(result)}")
    return result


def checked_path(value: str, *, required: bool = True) -> Path:
    path = Path(value)
    if not value or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"invalid repository evidence path: {value!r}")
    if ".acceptance-runs" in path.parts:
        raise ValueError(f"local VM artifact in ledger: {value}. Link a tracked acceptance report instead.")
    absolute = ROOT / path
    if required and not absolute.is_file():
        raise ValueError(f"missing evidence file: {value}")
    return absolute


def catalog_matches_target(entry: dict, target_id: str) -> bool:
    variant = "workstation" if target_id == "fedora-44-workstation-x86_64" else "server"
    fedora = entry.get("targets", {}).get("fedora", {})
    return ("44" in fedora.get("releases", [])
            and "x86_64" in fedora.get("architectures", [])
            and variant in fedora.get("variantIds", []))


def validate_security_lab_inventory(catalog: dict[str, dict], outcomes: list[dict]) -> dict:
    inventory_data = read_json(SECURITY_LAB_INVENTORY)
    packages = inventory_data.get("packages")
    if (inventory_data.get("schemaVersion") != 1 or
            inventory_data.get("target") != "fedora-44-workstation-x86_64" or
            inventory_data.get("groupId") != "security-lab" or
            inventory_data.get("observedDefaultMemberCount") != 137 or
            not isinstance(packages, list) or len(packages) != 137):
        raise ValueError("invalid Fedora Security Lab package inventory header or count")
    names = [item.get("packageName") for item in packages]
    if any(not isinstance(name, str) or not name for name in names) or len(names) != len(set(names)):
        raise ValueError("duplicate or invalid Security Lab package name")
    stages = Counter()
    for item in packages:
        stage = item.get("migrationStage")
        if stage not in {"profiled-06A", "profiled-06B", "profiled-06C", "profiled-06D", "profiled-06E", "profiled-06F", "profiled-06G", "profiled-06H", "profiled-06I", "profiled-06J", "profiled-06K", "profiled-06L", "profiled-06M", "profiled-06N", "profiled-06O", "profiled-06P", "profiled-06Q", "profiled-06R", "profiled-06S", "profiled-06T", "profiled-06U", "profiled-06V", "profiled-06W", "profiled-06X", "profiled-06Y", "profiled-06Z", "profiled-06AA", "profiled-06AB", "profiled-06AC", "profiled-06AD", "profiled-06AE", "profiled-06AF", "profiled-06AG", "profiled-06AH", "profiled-06AI", "profiled-06AJ", "profiled-06AK", "profiled-06AL", "profiled-06AM", "profiled-06AN", "profiled-06AO", "profiled-06AP", "catalog-only", "unmapped"}:
            raise ValueError(f"invalid Security Lab migration stage: {stage!r}")
        stages[stage] += 1
        identifier = item.get("operationId")
        if stage == "unmapped":
            if identifier is not None or item.get("catalogStatus") is not None:
                raise ValueError(f"unmapped Security Lab package has a v3 operation: {item['packageName']}")
            continue
        entry = catalog.get(identifier)
        if (not entry or entry.get("handler") != "dnf-package" or
                entry.get("packageName") != item.get("v3PackageName", item["packageName"]) or
                entry.get("status") != item.get("catalogStatus")):
            raise ValueError(f"Security Lab package mapping disagrees with catalog: {item['packageName']}")
        if stage == "profiled-06A" and entry.get("status") != "supported":
            raise ValueError(f"Security Lab 06A profile contains a non-supported operation: {identifier}")
    stage_profiles = {
        "profiled-06A": "fedora-security-lab-core",
        "profiled-06B": "fedora-security-lab-network",
        "profiled-06C": "fedora-security-lab-forensics",
        "profiled-06D": "fedora-security-lab-network-diagnostics",
        "profiled-06E": "fedora-security-lab-network-utilities",
        "profiled-06F": "fedora-security-lab-network-clients",
        "profiled-06G": "fedora-security-lab-dns-tools",
        "profiled-06H": "fedora-security-lab-network-discovery",
        "profiled-06I": "fedora-security-lab-network-traffic",
        "profiled-06J": "fedora-security-lab-forensic-media",
        "profiled-06K": "fedora-security-lab-system-monitoring",
        "profiled-06L": "fedora-security-lab-packet-observation",
        "profiled-06M": "fedora-security-lab-network-probing",
        "profiled-06N": "fedora-security-lab-host-integrity",
        "profiled-06O": "fedora-security-lab-snmp",
        "profiled-06P": "fedora-security-lab-password-recovery",
        "profiled-06Q": "fedora-security-lab-wireless",
        "profiled-06R": "fedora-security-lab-network-load-tools",
        "profiled-06S": "fedora-security-lab-network-credential-tools",
        "profiled-06T": "fedora-security-lab-network-monitoring",
        "profiled-06U": "fedora-security-lab-packet-generation",
        "profiled-06V": "fedora-security-lab-network-observation",
        "profiled-06W": "fedora-security-lab-filesystem-tools",
        "profiled-06X": "fedora-security-lab-dislocker",
        "profiled-06Y": "fedora-security-lab-console-clients",
        "profiled-06Z": "fedora-security-lab-web-tools",
        "profiled-06AA": "fedora-security-lab-data-sanitizers",
        "profiled-06AB": "fedora-security-lab-network-interception",
        "profiled-06AC": "fedora-security-lab-network-diagnostics-2",
        "profiled-06AD": "fedora-security-lab-storage-tools",
        "profiled-06AE": "fedora-security-lab-forensic-images",
        "profiled-06AF": "fedora-security-lab-network-path-tools",
        "profiled-06AG": "fedora-security-lab-security-desktop-tools",
        "profiled-06AH": "fedora-security-lab-process-inspection",
        "profiled-06AI": "fedora-security-lab-default-editor",
        "profiled-06AJ": "fedora-security-lab-nebula",
        "profiled-06AK": "fedora-security-lab-ntpsec",
        "profiled-06AL": "fedora-security-lab-openssh-core",
        "profiled-06AM": "fedora-security-lab-psad",
        "profiled-06AN": "fedora-security-lab-rats",
        "profiled-06AO": "fedora-security-lab-tripwire",
        "profiled-06AP": "fedora-security-lab-usbsniff",
    }
    profiled_ids = []
    for stage, profile_id in stage_profiles.items():
        profile = read_json(ROOT / "profiles" / f"{profile_id}.json")
        profile_ids = [item.get("id") for item in profile.get("operations", [])]
        stage_ids = [item["operationId"] for item in packages if item["migrationStage"] == stage]
        if (profile.get("id") != profile_id or not profile_ids or
                len(profile_ids) != len(set(profile_ids)) or set(profile_ids) != set(stage_ids)):
            raise ValueError(f"Security Lab profile and inventory disagree for {stage}")
        profiled_ids.extend(profile_ids)
    row = next((item for item in outcomes if item.get("key") == "workstation:package.SecurityLab"), None)
    if not row or set(row.get("v3Ids", [])) != set(profiled_ids):
        raise ValueError("Security Lab profile, inventory, and outcome ledger disagree")
    return {"total": len(packages), "profiled": sum(stages[stage] for stage in stage_profiles),
            "catalogOnly": stages["catalog-only"], "unmapped": stages["unmapped"]}


def validate() -> dict:
    data = read_json(LEDGER)
    if data.get("schemaVersion") != 1:
        raise ValueError("unsupported migration ledger schema")
    expected = source_groups()
    rows = data.get("outcomes")
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError(f"ledger must contain exactly {len(expected)} outcomes")
    catalog = {row["id"]: row for row in read_json(ROOT / "catalog" / "operations.json")["operations"]}
    workstation_names = set(inventory.function_names(ROOT / "lib-fedora.sh"))
    workstation_active, workstation_commented = inventory.workstation_selectors(workstation_names)
    server_inventory = read_json(ROOT / "migration" / "server-inventory.json")
    server_active = {name for preset in server_inventory["presets"].values() for name in preset["active"]}
    server_commented = {name for preset in server_inventory["presets"].values() for name in preset["commented"]}
    batches = data.get("batches")
    if not isinstance(batches, list) or not batches:
        raise ValueError("migration batches are missing")
    batch_ids = [batch.get("id") for batch in batches]
    if len(batch_ids) != len(set(batch_ids)) or any(not item for item in batch_ids):
        raise ValueError("duplicate or empty migration batch ID")
    batch_map = {batch["id"]: batch for batch in batches}
    for batch in batches:
        if not batch.get("family") or not batch.get("title") or not batch.get("nextAction"):
            raise ValueError(f"incomplete batch {batch['id']}")
        for link in batch.get("evidence", []):
            checked_path(link)
    exclusions = data.get("exclusions", [])
    exclusion_pairs = [(item.get("source"), item.get("sourceFunction")) for item in exclusions]
    expected_exclusions = ({("workstation", name) for name in inventory.WORKSTATION_OUT_OF_SCOPE}
                           | {("server", name) for name in inventory.SERVER_OUT_OF_SCOPE})
    if len(exclusion_pairs) != len(set(exclusion_pairs)) or set(exclusion_pairs) != expected_exclusions:
        raise ValueError("owner exclusions differ from the pinned v2 inventory")
    if any(not item.get("reason") for item in exclusions):
        raise ValueError("an owner exclusion lacks its reason")
    hardening = data.get("v31Hardening", [])
    hardening_ids = [item.get("id") for item in hardening]
    if len(hardening_ids) != len(set(hardening_ids)) or any(
        not item.get("title") or not item.get("trigger") or item.get("status") not in {"queued", "active", "complete"}
        for item in hardening
    ):
        raise ValueError("invalid v3.1 hardening queue")
    seen = set()
    batch_members = Counter()
    for row in rows:
        key = row.get("key")
        if not isinstance(key, str) or not KEY.fullmatch(key) or key in seen:
            raise ValueError(f"duplicate or invalid outcome key: {key!r}")
        seen.add(key)
        if expected.get(key) != row.get("sourceFunctions"):
            raise ValueError(f"source function coverage differs for {key}")
        source = key.split(":", 1)[0]
        active = set(workstation_active) if source == "workstation" else server_active
        commented = set(workstation_commented) if source == "workstation" else server_commented
        expected_coverage = ("active" if any(name in active for name in row["sourceFunctions"])
                             else "commented" if any(name in commented for name in row["sourceFunctions"])
                             else "library-only")
        if row.get("selectorCoverage") != expected_coverage:
            raise ValueError(f"selector coverage differs for {key}")
        batch_id = row.get("batch")
        if batch_id not in batch_map or row.get("family") != batch_map[batch_id]["family"]:
            raise ValueError(f"missing or inconsistent batch for {key}")
        batch_members[batch_id] += 1
        if row.get("risk") not in RISK or row.get("progress") not in PROGRESS:
            raise ValueError(f"invalid risk or progress for {key}")
        safety_domains = row.get("safetyDomains", [])
        if (not isinstance(safety_domains, list) or
                any(domain not in SAFETY_DOMAINS for domain in safety_domains) or
                len(safety_domains) != len(set(safety_domains))):
            raise ValueError(f"invalid safety-domain classification for {key}")
        if row.get("disposition") not in DISPOSITIONS:
            raise ValueError(f"invalid disposition for {key}")
        if row.get("v30Decision") not in {None, "keep", "retire", "defer"}:
            raise ValueError(f"invalid v3.0 owner decision for {key}")
        if row.get("v30Decision") == "retire" and (row["disposition"], row["progress"]) != ("retire", "resolved"):
            raise ValueError(f"v3.0 retirement disagrees with disposition for {key}")
        if row.get("v30Coverage") not in {None, "replacement"}:
            raise ValueError(f"invalid v3.0 coverage for {key}")
        if row.get("v30Coverage") == "replacement" and (
            row.get("v30Decision") != "keep" or (row["disposition"], row["progress"]) != ("replace", "resolved")
        ):
            raise ValueError(f"v3.0 replacement disagrees with disposition for {key}")
        if row.get("v30Coverage") == "replacement" and not any(
            link.startswith(("reference/", "docs/acceptance/")) for link in row.get("evidence", [])
        ):
            raise ValueError(f"v3.0 replacement lacks direct evidence for {key}")
        if row.get("target") != f"fedora-44-{source}-x86_64":
            raise ValueError(f"incorrect planned target for {key}")
        if not row.get("nextAction"):
            raise ValueError(f"missing next action for {key}")
        if not isinstance(row.get("v3Ids"), list) or not isinstance(row.get("evidence"), list):
            raise ValueError(f"invalid v3 ID or evidence list for {key}")
        if len(row["v3Ids"]) != len(set(row["v3Ids"])):
            raise ValueError(f"duplicate v3 ID for {key}")
        for identifier in row["v3Ids"]:
            if identifier not in catalog:
                raise ValueError(f"unknown v3 operation {identifier} for {key}")
        for link in row["evidence"]:
            checked_path(link)
        if not set(row.get("v31Hardening", [])) <= set(hardening_ids):
            raise ValueError(f"unknown v3.1 hardening item for {key}")
        progress, disposition = row["progress"], row["disposition"]
        if progress in {"unresolved", "assessed", "implemented"} and not row.get("blocker"):
            raise ValueError(f"incomplete outcome needs a blocker for {key}")
        if disposition == "review" and progress != "unresolved":
            raise ValueError(f"unreviewed outcome claims progress: {key}")
        if progress in {"operable", "supported"}:
            if disposition != "migrate" or not row["v3Ids"] or not row["evidence"]:
                raise ValueError(f"{key} claims an operation without mapping and evidence")
            if progress == "operable" and row["risk"] == "high":
                if not safety_domains:
                    raise ValueError(f"high-risk {key} needs an explicit safety-domain classification")
                deep_domains = DEEP_SAFETY_DOMAINS.intersection(safety_domains)
                if deep_domains:
                    review = row.get("safetyReview")
                    if not isinstance(review, dict) or review.get("status") != "passed":
                        raise ValueError(f"high-risk {key} needs its deep safety gate before runnable status")
                    review_domains = review.get("domains", [])
                    review_checks = review.get("checks", [])
                    review_evidence = review.get("evidence", [])
                    if (not isinstance(review_domains, list) or
                            any(domain not in DEEP_SAFETY_DOMAINS for domain in review_domains) or
                            not isinstance(review_checks, list) or
                            any(not isinstance(check, str) for check in review_checks) or
                            not isinstance(review_evidence, list) or
                            any(not isinstance(link, str) for link in review_evidence)):
                        raise ValueError(f"{key} has an invalid deep safety review record")
                    if not deep_domains <= set(review_domains):
                        raise ValueError(f"{key} deep safety review omits a classified domain")
                    required_checks = set().union(*(DEEP_DOMAIN_CHECKS.get(domain, set())
                                                    for domain in deep_domains))
                    if (not required_checks or not required_checks <= set(review_checks) or
                            not review_evidence or
                            any(link not in row["evidence"] for link in review_evidence)):
                        raise ValueError(f"{key} deep safety review lacks required checks or linked evidence")
                    review_text = "\n".join(
                        checked_path(link).read_text(encoding="utf-8").lower()
                        for link in review_evidence
                    )
                    if any(f"`{check}`" not in review_text for check in required_checks):
                        raise ValueError(f"{key} deep safety evidence does not document every required check")
            if progress == "operable" and not row["v31Hardening"]:
                raise ValueError(f"opt-in {key} lacks a named v3.1 hardening follow-up")
            evidence_records = []
            has_candidate = False
            for identifier in row["v3Ids"]:
                entry = catalog[identifier]
                allowed_statuses = {"supported"} if progress == "supported" else {"supported", "candidate"}
                if entry["status"] not in allowed_statuses or not catalog_matches_target(entry, row["target"]):
                    raise ValueError(f"{key} catalog status or target disagrees with progress")
                has_candidate = has_candidate or entry["status"] == "candidate"
                if progress == "supported":
                    checked_path(entry.get("acceptanceEvidence", ""))
            if progress == "operable" and not has_candidate:
                raise ValueError(f"operable {key} has no candidate operation requiring opt-in")
            for link in row["evidence"]:
                if link.startswith("docs/acceptance/"):
                    record = checked_path(link).read_text(encoding="utf-8")
                    if "pass" in record.lower() and "Fedora 44" in record and (
                        "Workstation" if source == "workstation" else "Server"
                    ) in record:
                        evidence_records.append(record)
            target_edition = "Workstation" if source == "workstation" else "Server"
            if target_edition not in " ".join(evidence_records) or not all(
                identifier in " ".join(evidence_records) for identifier in row["v3Ids"]
            ):
                raise ValueError(f"{key} lacks passing VM acceptance evidence")
        if progress == "resolved":
            if (disposition not in {"replace", "retire", "private", "unsupported"} or not row["evidence"]
                    or not row.get("reason") or not row.get("reviewTrigger")):
                raise ValueError(f"{key} lacks a documented non-operable resolution")
        if progress in {"operable", "supported", "resolved"} and row.get("blocker"):
            raise ValueError(f"completed outcome still has a blocker: {key}")
    if seen != set(expected):
        raise ValueError(f"source outcome coverage differs: missing={sorted(set(expected)-seen)}, extra={sorted(seen-set(expected))}")
    if set(batch_members) != set(batch_map):
        raise ValueError("empty migration batch")
    for batch_id, count in batch_members.items():
        if count > 6 or (count > 1 and batch_map[batch_id]["family"] != "desktop-user"
                         and any(row["batch"] == batch_id and row["risk"] == "high" for row in rows)):
            raise ValueError(f"oversized or mixed high-risk batch: {batch_id}")
    validate_security_lab_inventory(catalog, rows)
    return data


def summarize(data: dict) -> dict:
    rows = data["outcomes"]
    progress = Counter(row["progress"] for row in rows)
    disposition = Counter(row["disposition"] for row in rows if row["progress"] == "resolved")
    complete = sum(progress[item] for item in ("operable", "supported", "resolved"))
    package_settings = [row for row in rows if ":package." in row["key"] or ":setting." in row["key"]]
    excluded_packages = set()
    for item in data["exclusions"]:
        name = item["sourceFunction"]
        if item["source"] == "workstation" and name in {
            "InstallCitrixClient", "RemoveCitrixClient", "InstallOpera", "RemoveOpera"
        }:
            continue
        if name == "InstallqBittorrentServer":
            excluded_packages.add((item["source"], "qBittorrentServer"))
        elif name.startswith(("Install", "Remove")):
            prefix = "Install" if name.startswith("Install") else "Remove"
            if name[len(prefix):][:1].isupper():
                excluded_packages.add((item["source"], name[len(prefix):]))
    v30_total = len(package_settings) + len(excluded_packages)
    v30_operable = sum(row["progress"] in {"operable", "supported"} for row in package_settings)
    v30_retired = sum(row.get("v30Decision") == "retire" for row in package_settings)
    v30_replaced = sum(row.get("v30Coverage") == "replacement" for row in package_settings)
    v30_deferred = sum(row.get("v30Decision") == "defer" for row in package_settings)
    v30_kept = sum(row.get("v30Decision") == "keep" for row in package_settings)
    batches = []
    for batch in data["batches"]:
        members = [row for row in rows if row["batch"] == batch["id"]]
        done = sum(row["progress"] in {"operable", "supported", "resolved"} for row in members)
        capability_members = [row for row in members if ":package." in row["key"] or ":setting." in row["key"]]
        capability_operable = sum(row["progress"] in {"operable", "supported"} for row in capability_members)
        capability_retired = sum(row.get("v30Decision") == "retire" for row in capability_members)
        capability_replaced = sum(row.get("v30Coverage") == "replacement" for row in capability_members)
        batches.append({"id": batch["id"], "family": batch["family"], "title": batch["title"],
                        "total": len(members), "complete": done, "evidence": batch["evidence"],
                        "v30CapabilityTotal": len(capability_members),
                        "v30Operable": capability_operable,
                        "v30Retired": capability_retired,
                        "v30Replaced": capability_replaced,
                        "v30Gap": len(capability_members) - capability_operable - capability_retired - capability_replaced,
                        "risk": dict(Counter(row["risk"] for row in members)),
                        "nextAction": batch["nextAction"]})
    security_lab = validate_security_lab_inventory(
        {row["id"]: row for row in read_json(ROOT / "catalog" / "operations.json")["operations"]}, rows)
    return {"total": len(rows), "complete": complete, "percent": round(100*complete/len(rows), 1),
            "supported": progress["supported"], "operableCandidate": progress["operable"],
            "replaced": disposition["replace"],
            "runnable": progress["supported"] + progress["operable"],
            "requiresAllowCandidate": progress["operable"],
            "retired": disposition["retire"], "private": disposition["private"],
            "unsupported": disposition["unsupported"], "unresolved": len(rows)-complete,
            "v30PackageSetting": {"total": v30_total, "ledgered": len(package_settings),
                                  "excludedPackages": len(excluded_packages),
                                  "operable": v30_operable, "retired": v30_retired,
                                  "replaced": v30_replaced,
                                  "deferred": v30_deferred, "kept": v30_kept,
                                  "gap": v30_total-v30_operable-v30_retired-v30_replaced,
                                  "percent": round(100*v30_operable/v30_total, 1)},
            "securityLab": security_lab,
            "risk": dict(Counter(row["risk"] for row in rows)), "batches": batches,
            "v31Hardening": data["v31Hardening"]}


def render(data: dict) -> str:
    report = summarize(data)
    lines = ["# V2 to v3 migration progress", "",
             "Generated from `migration/outcomes.json`; run `python3 tools/migration_progress.py --summary` for a current CLI view.",
             "Source outcomes are counted separately from catalog operations. A disposition is not a working install.", "",
             f"**{report['complete']}/{report['total']} dispositioned ({report['percent']}%)**: "
             f"{report['supported']} supported, {report['operableCandidate']} opt-in candidate, "
             f"{report['replaced']} replaced, {report['retired']} retired, {report['private']} private, "
             f"{report['unsupported']} unsupported; {report['unresolved']} unresolved.", "",
             f"**v3.0 package/setting coverage: {report['v30PackageSetting']['operable']}/"
             f"{report['v30PackageSetting']['total']} operable ({report['v30PackageSetting']['percent']}%)**; "
             f"{report['v30PackageSetting']['retired']} owner-retired capabilities; "
             f"{report['v30PackageSetting']['replaced']} functional standalone replacements; "
             f"{report['v30PackageSetting']['gap']} still lack operable v3.0 coverage "
             f"({report['v30PackageSetting']['kept']} kept for work, "
             f"{report['v30PackageSetting']['deferred']} explicitly deferred). "
             f"{report['v30PackageSetting']['ledgered']} are tracked in the ledger; "
             f"{report['v30PackageSetting']['excludedPackages']} in-scope package outcomes remain unledgered. "
             "Documented decisions do not count as operable behavior.", "",
             f"**Security Lab group mapping: {report['securityLab']['profiled']}/"
             f"{report['securityLab']['total']} packages profiled; "
             f"{report['securityLab']['catalogOnly']} already have catalog operations awaiting profile placement; "
             f"{report['securityLab']['unmapped']} still need v3 operations.**", "",
             "For package and setting gaps, historical batch review triggers are v3.0 design prerequisites, not optional deferrals.", "",
             f"Runnable outcomes: {report['runnable']}; {report['requiresAllowCandidate']} require `--allow-candidate`. "
             "Owner exclusions: 2 Citrix functions, 2 Opera functions, and 7 host-specific server actions, outside the 185 outcomes.", "",
             "| Batch | Family | Risk | Dispositioned | v3.0 operable | v3.0 retired | v3.0 replaced | v3.0 gap | Evidence | Next action |",
             "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |"]
    for batch in report["batches"]:
        links = ", ".join(f"[{Path(path).name}](../../{path})" for path in batch["evidence"]) or "—"
        risk = ", ".join(f"{level} {count}" for level, count in sorted(batch["risk"].items()))
        lines.append(f"| `{batch['id']}` | {batch['title']} | {risk} | {batch['complete']}/{batch['total']} | "
                     f"{batch['v30Operable']}/{batch['v30CapabilityTotal']} | {batch['v30Retired']} | "
                     f"{batch['v30Replaced']} | {batch['v30Gap']} | "
                     f"{links} | {batch['nextAction']} |")
    lines += ["", "## v3.1 hardening queue", "",
              "These items do not replace v3.0 safety checks for data, storage, encryption, or security behavior.", "",
              "| ID | Item | Trigger | Status |", "| --- | --- | --- | --- |"]
    for item in data["v31Hardening"]:
        lines.append(f"| `{item['id']}` | {item['title']} | {item['trigger']} | {item['status']} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--summary", action="store_true", help="print a concise progress summary (default)")
    mode.add_argument("--json", action="store_true", help="print machine-readable progress")
    mode.add_argument("--check", action="store_true", help="validate ledger and generated report without writes")
    mode.add_argument("--write-docs", action="store_true", help="write the generated progress report")
    parser.add_argument("--version", action="version", version=f"migration-progress {VERSION}")
    args = parser.parse_args()
    try:
        data = validate()
        expected = render(data)
        if args.check and (not REPORT.is_file() or REPORT.read_text(encoding="utf-8") != expected):
            raise ValueError("progress report is stale; run --write-docs")
        if args.write_docs:
            REPORT.parent.mkdir(parents=True, exist_ok=True)
            REPORT.write_text(expected, encoding="utf-8")
        if args.json:
            print(json.dumps(summarize(data), indent=2))
        elif args.summary or not (args.check or args.write_docs):
            report = summarize(data)
            print(f"v2 outcomes: {report['complete']}/{report['total']} ({report['percent']}%) dispositioned")
            print(f"supported={report['supported']} opt-in-candidate={report['operableCandidate']} "
                  f"replaced={report['replaced']} retired={report['retired']} private={report['private']} "
                  f"unsupported={report['unsupported']} unresolved={report['unresolved']}")
            print(f"runnable={report['runnable']} requires-allow-candidate={report['requiresAllowCandidate']}")
            coverage = report["v30PackageSetting"]
            print(f"v3.0 package/setting coverage={coverage['operable']}/{coverage['total']} "
                  f"({coverage['percent']}%) retired={coverage['retired']} replaced={coverage['replaced']} "
                  f"kept={coverage['kept']} deferred={coverage['deferred']} gap={coverage['gap']} "
                  f"in-scope-unledgered-packages={coverage['excludedPackages']}")
            security_lab = report["securityLab"]
            print(f"Security Lab group members={security_lab['profiled']}/{security_lab['total']} profiled, "
                  f"{security_lab['catalogOnly']} catalog-only, {security_lab['unmapped']} unmapped")
            for batch in report["batches"]:
                print(f"{batch['id']}: dispositioned={batch['complete']}/{batch['total']} "
                      f"v3.0-operable={batch['v30Operable']}/{batch['v30CapabilityTotal']} "
                      f"gap={batch['v30Gap']} - {batch['nextAction']}")
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"Migration progress invalid: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
