"""Inspect local App Store metadata and documented competitor snapshots."""

import math
import re
from datetime import date, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from audit_support import check, read_text, resolve_path
from compare_store_metadata import DEFAULT_THRESHOLDS, compare


FIELD_LIMITS = {
    "name": 30, "subtitle": 30, "description": 4000,
    "promotional_text": 170, "keywords": 100,
}
URL_FIELDS = {"support_url", "privacy_url", "marketing_url", "terms_url"}
ALIASES = {
    "title": "name", "app_name": "name", "full_description": "description",
    "privacy_policy_url": "privacy_url", "eula_url": "terms_url",
}
FIELDS = set(FIELD_LIMITS) | URL_FIELDS
APP_INFO = "https://developer.apple.com/help/app-store-connect/reference/app-information/app-and-compliance-information/"
VERSION_INFO = "https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information/"
METADATA_RULE = "https://developer.apple.com/app-store/review/guidelines/#accurate-metadata"


def fields_from_directory(directory, inputs, findings):
    fields = {}
    if not directory.is_dir():
        return fields
    for path in sorted(directory.glob("*.txt")):
        field = ALIASES.get(path.stem, path.stem)
        if field not in FIELDS:
            continue
        value = read_text(path, inputs).strip()
        if field in fields and fields[field] != value:
            findings.append(check(
                "metadata.conflicting_files", "review", path,
                "Multiple files provide different values for " + field + ".",
                "Confirm which value will be submitted.",
            ))
        fields[field] = value
    return fields


def load_metadata(config, base, inputs, findings):
    if "metadata" in config and "metadata_dir" in config:
        raise ValueError("Use metadata or metadata_dir for one audit run.")
    if "metadata" in config:
        return config["metadata"]
    if "metadata_dir" not in config:
        return {}
    directory = resolve_path(config["metadata_dir"], base)
    if not directory.is_dir():
        findings.append(check(
            "metadata.unavailable", "review", directory,
            "The metadata directory is unavailable.", "Provide the submitted listing export.",
        ))
        return {}
    shared = fields_from_directory(directory, inputs, findings)
    defaults = fields_from_directory(directory / "default", inputs, findings)
    locales = {}
    for folder in sorted(directory.iterdir()):
        if folder.is_dir() and re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", folder.name):
            own = fields_from_directory(folder, inputs, findings)
            locales[folder.name] = {**shared, **defaults, **own}
    if not locales and (shared or defaults):
        locale = config.get("app", {}).get("primary_locale", "en-US")
        locales[locale] = {**shared, **defaults}
    return locales


def inspect_url(value, subject, live):
    try:
        parsed = urlsplit(value)
        valid = parsed.scheme in {"https", "http"} and parsed.hostname and not parsed.username
        valid = valid and not any(character.isspace() for character in value)
        valid = valid and parsed.port != 0
    except ValueError:
        valid = False
    if not valid:
        return check("metadata.url", "fail", subject, "Invalid public HTTP(S) URL.",
                     "Set the correct public page URL.", VERSION_INFO)
    hostname = parsed.hostname.lower()
    if hostname in {"localhost", "example.com", "example.org", "example.net", "127.0.0.1", "::1"} or hostname.endswith((".invalid", ".test", ".localhost", ".example")):
        return check("metadata.url", "fail", subject, "The URL points to a placeholder or local host.",
                     "Use the actual public page for this game.", VERSION_INFO)
    if not live:
        return check("metadata.url", "pass", subject, "URL syntax checked.",
                     details={"url": value, "reachability": "not_checked"})
    try:
        request = Request(value, method="HEAD", headers={"User-Agent": "UnityReleaseAudit/1.1"})
        try:
            response = urlopen(request, timeout=8)
        except HTTPError as error:
            if error.code != 405:
                raise
            response = urlopen(Request(value, headers={"Range": "bytes=0-0"}), timeout=8)
        with response:
            status = response.status
        return check("metadata.url", "pass", subject, "Public page responded.",
                     details={"url": value, "http_status": status})
    except HTTPError as error:
        status = "review"
        if error.code in {404, 410}:
            status = "fail"
        return check("metadata.url", status, subject,
                     "The public page returned HTTP " + str(error.code) + ".",
                     "Verify the page in a browser and correct the URL if necessary.",
                     VERSION_INFO)
    except (OSError, URLError, ValueError) as error:
        return check("metadata.url", "review", subject, "URL reachability could not be verified.",
                     "Check the public page manually.", details={"error": str(error)})


def inspect_fields(locale, fields, live):
    findings = []
    for field, value in fields.items():
        if not isinstance(value, str):
            raise ValueError(locale + "/" + field + " must be a string.")
    for field in ("name", "description", "keywords", "support_url", "privacy_url"):
        if not fields.get(field, "").strip():
            findings.append(check(
                "metadata.required", "review", locale + "/" + field,
                "The submitted value is missing.", "Provide the actual submitted value.",
                VERSION_INFO,
            ))
    for field, value in fields.items():
        subject = locale + "/" + field
        if not value.strip():
            continue
        if field in FIELD_LIMITS:
            too_long = len(value) > FIELD_LIMITS[field]
            if field == "keywords":
                too_long = too_long or len(value.encode("utf-8")) > 100
            too_short = field == "name" and len(value) < 2
            status = "pass"
            if too_long or too_short:
                status = "fail"
            findings.append(check(
                "metadata.length", status, subject,
                "Field length checked.", "Adjust the submitted text to the field limit.",
                VERSION_INFO,
                {"characters": len(value), "utf8_bytes": len(value.encode("utf-8")),
                 "maximum_characters": FIELD_LIMITS[field]},
            ))
        if field in URL_FIELDS:
            findings.append(inspect_url(value, subject, live))
        if field in FIELD_LIMITS and re.search(r"\b(lorem ipsum|fixme|your app name)\b", value, re.I):
            findings.append(check(
                "metadata.placeholder", "review", subject,
                "Possible unfinished listing copy.", "Check and replace unfinished copy.",
                METADATA_RULE,
            ))
    keywords = fields.get("keywords", "")
    if keywords:
        terms = [term.strip().casefold() for term in keywords.split(",") if term.strip()]
        if len(terms) != len(set(terms)):
            findings.append(check(
                "metadata.duplicate_keywords", "review", locale + "/keywords",
                "Repeated keyword entries found.", "Review the repeated entries.",
                METADATA_RULE,
            ))
    return findings


def inspect_comparisons(config, metadata):
    findings = []
    competitors = config.get("competitors", [])
    if not competitors:
        return [check(
            "comparison.coverage", "review", "competitors",
            "No competitor metadata snapshots were provided.",
            "Provide the relevant public listing snapshots and their sources.",
        )]
    thresholds = {**DEFAULT_THRESHOLDS, **config.get("thresholds", {})}
    for field, value in thresholds.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError("Invalid comparison threshold for " + field)
    for index, competitor in enumerate(competitors):
        label = str(competitor.get("app_id") or index)
        if config.get("app", {}).get("apple_id") and competitor.get("app_id") == config["app"]["apple_id"]:
            findings.append(check("comparison.self", "not_applicable", label,
                                  "This record belongs to the same app update."))
            continue
        source = competitor.get("source_url", "")
        observed = None
        try:
            observed = date.fromisoformat(competitor.get("observed_on", ""))
        except ValueError:
            pass
        if not source.startswith(("https://", "http://")) or not observed or observed > datetime.now().astimezone().date():
            findings.append(check(
                "comparison.provenance", "review", label,
                "The reference needs a source URL and observation date.",
                "Record the origin of the comparison text.",
            ))
        for locale, fields in metadata.items():
            reference = competitor.get("metadata", {}).get(locale)
            if reference is None:
                findings.append(check(
                    "comparison.locale", "not_checked", label + "/" + locale,
                    "No reference snapshot for this locale.", source=source,
                ))
                continue
            for field in ("name", "subtitle", "description", "promotional_text", "keywords"):
                current = fields.get(field, "")
                if not current:
                    continue
                other = reference.get(field)
                subject = locale + "/" + field + " vs " + label
                if not other:
                    findings.append(check(
                        "comparison.unavailable", "not_checked", subject,
                        "The reference field is unavailable.", source=source,
                    ))
                    continue
                try:
                    result = compare(field, current, other, thresholds[field])
                except ValueError as error:
                    findings.append(check(
                        "comparison.unsupported_text", "review", subject,
                        "The configured metric could not compare these values.",
                        "Review the text and its language manually.", source,
                        {"error": str(error)},
                    ))
                    continue
                status = "pass"
                if result["status"] == "not_accepted":
                    status = "fail"
                elif result["status"] == "needs_review":
                    status = "review"
                elif field in {"description", "promotional_text"} and not locale.lower().startswith("en"):
                    status = "review"
                    result["language_review"] = "Confirm tokenization and thresholds for this locale."
                findings.append(check(
                    "comparison.similarity", status, subject,
                    "Compared using the team's configured metric.",
                    "Review the matched text and revise the listing where required.",
                    source, result,
                ))
    return findings


def inspect_sku(config):
    app = config.get("app", {})
    sku = app.get("sku")
    if not sku:
        return [check("identity.sku", "review", "SKU",
                      "The App Store Connect SKU is missing.", "Provide the current app SKU.")]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", sku):
        return [check("identity.sku", "fail", "SKU",
                      "Invalid SKU format.", "Correct the SKU before creating the record.", APP_INFO)]
    inventory = config.get("sku_inventory")
    if inventory is None:
        return [check("identity.sku", "review", sku,
                      "Account inventory was not provided.", "Check the SKU against your account records.", APP_INFO)]
    app_id = app.get("apple_id")
    collisions = [
        entry for entry in inventory
        if entry.get("sku") == sku and not (app_id and entry.get("apple_id") == app_id)
    ]
    status = "pass"
    if collisions:
        status = "fail"
    return [check("identity.sku", status, sku, "SKU checked against the provided account inventory.",
                  "Resolve a conflicting app record before submission.", APP_INFO,
                  {"collisions": collisions})]


def inspect_listing(config, base, inputs, live=False):
    findings = []
    metadata = load_metadata(config, base, inputs, findings)
    if not metadata:
        findings.append(check(
            "metadata.coverage", "review", "App Store listing",
            "No submitted metadata was available.", "Provide metadata or metadata_dir.",
        ))
    for locale, fields in metadata.items():
        findings.extend(inspect_fields(locale, fields, live))
    findings.extend(inspect_comparisons(config, metadata))
    findings.extend(inspect_sku(config))
    return findings, metadata
