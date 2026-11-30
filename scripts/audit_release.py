#!/usr/bin/env python3
"""Run the Unity iOS release checks and publish structured audit reports."""

import argparse
import hashlib
import html
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import uuid
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

# Configure this before helper imports to keep the installed Skill free of bytecode files.
sys.dont_write_bytecode = True


def update_before_imports():
    """Reload the entry point after an update, before loading versioned helpers."""
    if (os.environ.get("UNITY_IOS_REVIEW_AUTO_UPDATE") == "0"
            or os.environ.pop("UNITY_IOS_REVIEW_SKIP_UPDATE", None) == "1"
            or any(value in {"-h", "--help"} for value in sys.argv[1:])):
        return
    updater = Path(__file__).resolve().with_name("update_skill.py")
    try:
        completed = subprocess.run(
            [sys.executable, "-B", str(updater), "--auto"],
            capture_output=True, text=True, timeout=40,
        )
        result = json.loads(completed.stdout)
        if completed.returncode != 0 or result.get("status") == "error":
            print("Skill update skipped: " + str(result.get("message", completed.stderr)), file=sys.stderr)
        elif result.get("status") == "updated":
            print("Skill updated to " + result["latest"] + "; restarting the audit.", file=sys.stderr)
            os.environ["UNITY_IOS_REVIEW_SKIP_UPDATE"] = "1"
            os.execv(sys.executable, [sys.executable, "-B", str(Path(__file__).resolve()), *sys.argv[1:]])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print("Skill update unavailable; using the installed version: " + str(error), file=sys.stderr)


if __name__ == "__main__":
    update_before_imports()

from audit_support import (  # noqa: E402
    check,
    file_digests,
    file_hash,
    load_json,
    resolve_path,
    walk_files,
)
from compare_store_metadata import DEFAULT_THRESHOLDS, compare  # noqa: E402
from inspect_ios import inspect_ios  # noqa: E402
from inspect_listing import FIELDS, inspect_listing  # noqa: E402


RULES_VERIFIED_ON = "2026-11-27"
CORE_MANUAL_CHECKS = {
    "game_experience", "content_rights", "store_visuals", "release_history",
    "service_ownership", "privacy_runtime", "device_test", "age_rating",
}
FEATURE_CHECKS = {
    "iap": "purchases", "subscriptions": "subscription_terms",
    "accounts": "account_deletion", "social_login": "login_options",
    "tracking": "att_runtime", "ads": "ad_behavior",
}
FEATURES = set(FEATURE_CHECKS) | {"camera", "microphone", "location"}
MANUAL_REVIEW_IDS = {
    "ios.export_declaration", "ios.transport_security", "source.reference_marker",
    "comparison.unsupported_text", "comparison.similarity", "ios.localized_name",
}
CONFIG_KEYS = {
    "app", "exported_project", "built_app", "metadata", "metadata_dir",
    "competitors", "asset_pairs", "asset_scope", "sku_inventory", "features",
    "manual", "thresholds", "reference_markers", "additional_inputs",
}


def validate_metadata(value, label):
    if not isinstance(value, dict):
        raise ValueError(label + " must map locales to field objects.")
    for locale, fields in value.items():
        if not isinstance(locale, str) or not locale.strip() or not isinstance(fields, dict):
            raise ValueError(label + " contains an invalid locale or field object.")
        for field, text in fields.items():
            if field not in FIELDS or (text is not None and not isinstance(text, str)):
                raise ValueError(label + "/" + locale + "/" + field + " has an invalid field or value.")


def validate_config(config):
    if not isinstance(config, dict):
        raise ValueError("The configuration root must be an object.")
    unknown = set(config) - CONFIG_KEYS
    if unknown:
        raise ValueError("Unknown configuration keys: " + ", ".join(sorted(unknown)))
    for key in ("app", "features", "manual", "thresholds"):
        if key in config and not isinstance(config[key], dict):
            raise ValueError(key + " must be an object.")
    for key in ("built_app", "exported_project", "metadata_dir"):
        if key in config and (not isinstance(config[key], str) or not config[key].strip()):
            raise ValueError(key + " must be a nonempty path string.")
    for key, value in config.get("app", {}).items():
        if key not in {"apple_id", "bundle_id", "version", "build", "sku", "primary_locale"} or not isinstance(value, str):
            raise ValueError("app/" + key + " must be a string.")
    if config.get("features", {}).get("subscriptions") is True and config.get("features", {}).get("iap") is False:
        raise ValueError("subscriptions true conflicts with iap false.")
    for feature, value in config.get("features", {}).items():
        if feature not in FEATURES or (value is not None and type(value) is not bool):
            raise ValueError("Invalid feature declaration: " + feature)
    for field, value in config.get("thresholds", {}).items():
        if field not in DEFAULT_THRESHOLDS or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError("Invalid threshold: " + field)
    for key in ("competitors", "asset_pairs", "sku_inventory"):
        if key in config and (not isinstance(config[key], list) or not all(isinstance(item, dict) for item in config[key])):
            raise ValueError(key + " must be an array of objects.")
    if "metadata" in config:
        validate_metadata(config["metadata"], "metadata")
        if any(text is None for fields in config["metadata"].values() for text in fields.values()):
            raise ValueError("Current listing values must be strings; omit unavailable fields.")
    for competitor in config.get("competitors", []):
        validate_metadata(competitor.get("metadata", {}), "competitors/metadata")
        for field in ("app_id", "source_url", "observed_on", "bundle_id"):
            if field in competitor and not isinstance(competitor[field], str):
                raise ValueError("competitors/" + field + " must be a string.")
    for entry in config.get("sku_inventory", []):
        if not isinstance(entry.get("sku"), str) or not entry["sku"].strip():
            raise ValueError("Each SKU inventory record needs a nonempty sku string.")
        if "apple_id" in entry and not isinstance(entry["apple_id"], str):
            raise ValueError("SKU inventory apple_id must be a string.")
    for key in ("reference_markers", "additional_inputs"):
        if key in config and (not isinstance(config[key], list) or not all(isinstance(item, str) and item.strip() for item in config[key])):
            raise ValueError(key + " must be an array of nonempty strings.")
    if config.get("asset_scope", "todo") not in {"complete", "none", "todo"}:
        raise ValueError("asset_scope must be complete, none or todo.")
    if config.get("asset_scope") == "none" and config.get("asset_pairs"):
        raise ValueError("asset_scope none conflicts with nonempty asset_pairs.")
    for pair in config.get("asset_pairs", []):
        for key in ("current", "reference"):
            if not isinstance(pair.get(key), str) or not pair[key].strip():
                raise ValueError("Each asset pair requires current and reference file paths.")
    manual = config.get("manual", {})
    for key in ("fingerprint", "checked_on"):
        if key in manual and not isinstance(manual[key], str):
            raise ValueError("manual/" + key + " must be a string.")
    if not isinstance(manual.get("checks", {}), dict):
        raise ValueError("manual/checks must be an object.")
    for name, entry in manual.get("checks", {}).items():
        if not isinstance(entry, dict) or entry.get("status") not in {"pass", "fail", "todo", "n/a"}:
            raise ValueError("Invalid manual check: " + name)
        if not isinstance(entry.get("evidence", ""), str):
            raise ValueError("Manual evidence must be a string: " + name)
    resolutions = manual.get("resolutions", [])
    if not isinstance(resolutions, list):
        raise ValueError("manual/resolutions must be an array.")
    for entry in resolutions:
        if not isinstance(entry, dict) or entry.get("id") not in MANUAL_REVIEW_IDS:
            raise ValueError("Unsupported manual resolution identifier.")
        if entry.get("status") not in {"pass", "n/a"}:
            raise ValueError("A manual resolution status must be pass or n/a.")
        for key in ("subject", "evidence"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise ValueError("Manual resolution " + key + " must be nonempty.")


def inspect_assets(config, base, inputs):
    findings = []
    scope = config.get("asset_scope", "todo")
    pairs = config.get("asset_pairs", [])
    if scope == "none":
        return [check("assets.scope", "not_applicable", "competitor resources",
                      "The configuration declares no directly reused or adapted competitor resources.")]
    if scope != "complete" or not pairs:
        findings.append(check(
            "assets.scope", "review", "competitor resources",
            "The asset comparison inventory is incomplete.",
            "Record the full set of applicable 2D/3D resource pairs, or declare none with evidence.",
        ))
    for index, pair in enumerate(pairs):
        current = resolve_path(pair["current"], base)
        reference = resolve_path(pair["reference"], base)
        subject = str(index) + "/" + str(current)
        if not current.is_file() or not reference.is_file():
            findings.append(check(
                "assets.md5", "review", subject,
                "A current or reference file is unavailable.",
                "Provide both files from the same processing stage.",
                details={"current": str(current), "reference": str(reference)},
            ))
            continue
        current_hashes = file_digests(current, ("md5", "sha256"))
        reference_hashes = file_digests(reference, ("md5", "sha256"))
        current_md5 = current_hashes["md5"]
        reference_md5 = reference_hashes["md5"]
        inputs[str(current)] = current_hashes["sha256"]
        inputs[str(reference)] = reference_hashes["sha256"]
        status = "pass"
        if current_md5 == reference_md5:
            status = "fail"
        findings.append(check(
            "assets.md5", status, subject, "Compared using the team's MD5 requirement.",
            "Modify or replace the actual resource, then recompute and verify its rights and delivery.",
            details={
                "current": str(current), "reference": str(reference),
                "current_md5": current_md5, "reference_md5": reference_md5,
                "level": pair.get("level", ""), "kind": pair.get("kind", ""),
            },
        ))
    return findings


def inspect_bundle_names(config, info, localized, locales):
    findings = []
    if not info:
        return findings
    default_name = info.get("CFBundleDisplayName") or info.get("CFBundleName")
    if not isinstance(default_name, str) or not default_name.strip():
        return [check("identity.bundle_name", "review", "compiled app",
                      "The app's display name needs verification.")]
    threshold = config.get("thresholds", {}).get("bundle_name", 80.0)
    if not locales:
        locales = [config.get("app", {}).get("primary_locale", "en-US")]
    for locale in locales:
        name = localized.get(locale, localized.get(locale.split("-")[0], default_name))
        for index, reference in enumerate(config.get("competitors", [])):
            if config.get("app", {}).get("apple_id") and reference.get("app_id") == config["app"]["apple_id"]:
                continue
            other = reference.get("metadata", {}).get(locale, {}).get("name")
            if not other:
                continue
            try:
                result = compare("bundle_name", name, other, threshold)
            except ValueError:
                findings.append(check(
                    "comparison.bundle_name", "review", name,
                    "The compiled name needs manual comparison.",
                ))
                continue
            status = "pass"
            if result["status"] == "not_accepted":
                status = "fail"
            findings.append(check(
                "comparison.bundle_name", status,
                locale + "/" + name + " vs " + str(reference.get("app_id") or index),
                "Compared the compiled app name with the reference listing name.",
                "Review and correct the submitted branding.",
                reference.get("source_url", ""), result,
            ))
    return findings


def inspect_competitor_ids(config, info):
    findings = []
    actual = info.get("CFBundleIdentifier", "")
    if not isinstance(actual, str):
        return findings
    for reference in config.get("competitors", []):
        other = reference.get("bundle_id")
        if not other or not actual:
            continue
        if config.get("app", {}).get("apple_id") and reference.get("app_id") == config["app"]["apple_id"]:
            continue
        status = "pass"
        if actual.casefold() == other.casefold():
            status = "fail"
        findings.append(check(
            "identity.competitor_bundle", status, str(reference.get("app_id", other)),
            "Compared complete Bundle IDs against the supplied reference.",
            "Confirm this game's own app identity.",
            details={"current": actual, "reference": other},
        ))
    return findings


def fingerprint(config, inputs):
    configured = {key: value for key, value in config.items() if key != "manual"}
    payload = {"config": configured, "inputs": inputs}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def attestation_context(config, expected_fingerprint):
    manual = config.get("manual", {})
    fingerprint_matches = manual.get("fingerprint") == expected_fingerprint
    date_valid = False
    try:
        checked_on = date.fromisoformat(manual.get("checked_on", ""))
        date_valid = checked_on <= datetime.now().astimezone().date()
    except (ValueError, TypeError):
        pass
    return fingerprint_matches, date_valid


def inspect_manual(config, expected_fingerprint):
    findings = []
    manual = config.get("manual", {})
    checks = manual.get("checks", {})
    names = CORE_MANUAL_CHECKS | set(checks)
    for feature in sorted(FEATURES):
        if config.get("features", {}).get(feature) is None:
            findings.append(check(
                "features.declaration", "review", feature,
                "Feature applicability has not been declared.",
                "Confirm whether this game includes the feature.",
            ))
    for feature, name in FEATURE_CHECKS.items():
        enabled = config.get("features", {}).get(feature)
        if enabled is False and name not in checks:
            findings.append(check("manual." + name, "not_applicable", name,
                                  "The configuration declares the related feature absent."))
        else:
            names.add(name)
    if config.get("asset_pairs"):
        names.add("asset_delivery")
    fingerprint_matches, date_valid = attestation_context(config, expected_fingerprint)
    for name in sorted(names):
        entry = checks.get(name, {"status": "todo"})
        evidence = entry.get("evidence", "").strip()
        status = "review"
        message = "Manual verification is still required."
        if entry["status"] == "fail":
            status = "fail"
            message = "A failed manual check was recorded."
        elif entry["status"] in {"pass", "n/a"} and evidence and fingerprint_matches and date_valid:
            status = "pass"
            if entry["status"] == "n/a":
                status = "not_applicable"
            message = "Recorded evidence is associated with this input snapshot."
        findings.append(check(
            "manual." + name, status, name, message,
            "Verify this item on the release build and record evidence, date and the report fingerprint.",
            details={"recorded_status": entry["status"], "evidence": evidence,
                     "fingerprint_matches": fingerprint_matches, "date_valid": date_valid},
        ))
    return findings


def apply_manual_resolutions(findings, config, snapshot):
    fingerprint_matches, date_valid = attestation_context(config, snapshot)
    if not fingerprint_matches or not date_valid:
        return
    for resolution in config.get("manual", {}).get("resolutions", []):
        matching = [
            item for item in findings
            if item["id"] == resolution["id"] and item["subject"] == resolution["subject"]
        ]
        if not matching:
            findings.append(check(
                "manual.unmatched_resolution", "review", resolution["subject"],
                "A recorded resolution has no matching finding in this run.",
                "Recheck the finding identifier and subject against the current report.",
            ))
        for item in matching:
            if item["status"] != "review":
                continue
            item["status"] = "pass"
            if resolution["status"] == "n/a":
                item["status"] = "not_applicable"
            item["details"]["manual_resolution"] = resolution


def version():
    content = (Path(__file__).resolve().parents[1] / "SKILL.md").read_text(encoding="utf-8")
    match = re.search(r'^\s{2}version:\s*["\']?([0-9]+\.[0-9]+\.[0-9]+)', content, re.MULTILINE)
    if not match:
        raise ValueError("The Skill metadata.version is unavailable.")
    return match.group(1)


def summarize(findings):
    counts = Counter(item["status"] for item in findings)
    status, code = "checks_completed", 0
    if counts["review"]:
        status, code = "incomplete", 3
    if counts["fail"]:
        status, code = "blocked", 2
    return {"status": status, "exit_code": code, "counts": dict(counts)}


def markdown_report(report):
    def cell(value):
        return html.escape(str(value)).replace("|", r"\|").replace("\n", "<br>")

    lines = [
        "# Unity iOS 验收结果", "",
        "Skill v" + report["skill_version"],
        "", "当前状态 " + report["summary"]["status"],
        "", "输入指纹 " + report["fingerprint"],
        "", "规则核对日期 " + RULES_VERIFIED_ON,
        "", "MD5 和重复度上限采用团队内部标准，验收结论需要结合实际体验和素材权利。",
        "", "| 状态 | 检查项 | 对象 | 说明 | 处理建议 |",
        "| --- | --- | --- | --- | --- |",
    ]
    order = {"fail": 0, "review": 1, "not_checked": 2, "pass": 3, "not_applicable": 4}
    for item in sorted(report["checks"], key=lambda item: order[item["status"]]):
        values = (item["status"], item["id"], item["subject"], item["message"], item["fix"])
        lines.append("| " + " | ".join(cell(value) for value in values) + " |")
    lines.extend(["", "完整哈希、分数、来源和证据见同目录的 audit.json。", ""])
    return "\n".join(lines)


def publish(report, output):
    output.mkdir(parents=True, exist_ok=True)
    identifier = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    destination = output / ("audit-" + identifier)
    with tempfile.TemporaryDirectory(dir=output, prefix=".audit-") as temporary:
        staged = Path(temporary)
        (staged / "audit.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        (staged / "audit.md").write_text(markdown_report(report), encoding="utf-8")
        os.replace(staged, destination)
    return destination


def run(project, config, base, output, live=False, config_path=None):
    inputs = {}
    findings, metadata = inspect_listing(config, base, inputs, live)
    native_findings, info, built_app = inspect_ios(project, config, base, inputs)
    findings.extend(native_findings)
    findings.extend(inspect_assets(config, base, inputs))
    findings.extend(inspect_bundle_names(
        config, info.get("built_app", {}), info.get("localized_names", {}), sorted(metadata),
    ))
    findings.extend(inspect_competitor_ids(config, info.get("built_app", {})))
    for value in config.get("additional_inputs", []):
        path = resolve_path(value, base)
        if path.is_file():
            inputs[str(path)] = file_hash(path)
        else:
            findings.append(check("snapshot.additional_input", "review", path,
                                  "An additional declared input is unavailable."))
    if built_app and built_app.is_dir():
        if output == built_app or built_app in output.parents:
            raise ValueError("Choose a report output directory outside the compiled app.")
        actual_files = {str(path) for path in walk_files(built_app, {".git", "DerivedData", "__pycache__"})}
        recorded_files = {path for path in inputs if Path(path) == built_app or built_app in Path(path).parents}
        if actual_files != recorded_files:
            findings.append(check("snapshot.inventory", "review", built_app,
                                  "The compiled app file inventory changed during inspection."))
    for value, expected in inputs.items():
        path = Path(value)
        if not path.is_file() or file_hash(path) != expected:
            findings.append(check("snapshot.changed", "review", path,
                                  "An input changed during inspection.", "Run the audit again on a stable build."))
    if config_path:
        inputs.pop(str(config_path), None)
    snapshot = fingerprint(config, inputs)
    findings.extend(inspect_manual(config, snapshot))
    apply_manual_resolutions(findings, config, snapshot)
    report = {
        "schema_version": 1,
        "skill_version": version(),
        "rules_verified_on": RULES_VERIFIED_ON,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": str(project),
        "fingerprint": snapshot,
        "summary": summarize(findings),
        "coverage": {
            "locales": sorted(metadata),
            "built_app": str(built_app) if built_app else None,
            "input_file_count": len(inputs),
            "live_url_checks": live,
        },
        "checks": findings,
        "input_sha256": inputs,
    }
    destination = publish(report, output)
    print(json.dumps({"report": str(destination), **report["summary"]}, ensure_ascii=False))
    return report["summary"]["exit_code"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check-urls", action="store_true")
    args = parser.parse_args()
    try:
        project = args.project.expanduser().resolve()
        if not project.is_dir():
            raise ValueError("The project directory is unavailable.")
        config = {}
        base = project
        config_path = None
        if args.config:
            path = args.config.expanduser().resolve()
            config_path = path
            config = load_json(path)
            base = path.parent
        validate_config(config)
        return run(project, config, base, args.output.expanduser().resolve(), args.check_urls, config_path)
    except (OSError, ValueError, TypeError) as error:
        print(json.dumps({"status": "input_error", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
