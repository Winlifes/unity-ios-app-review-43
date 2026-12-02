"""Inspect Unity source indicators and supplied iOS export/build files."""

import json
import plistlib
import re
import shutil
import subprocess
from urllib.parse import urlsplit
from xml.parsers.expat import ExpatError

from audit_support import check, file_hash, read_bytes, read_text, resolve_path, walk_files


PRIVACY_DOC = "https://developer.apple.com/documentation/technotes/tn3181-debugging-invalid-privacy-manifest"
IDENTITY_DOC = "https://developer.apple.com/documentation/bundleresources/information-property-list/cfbundleidentifier"
EXPORT_DOC = "https://developer.apple.com/documentation/bundleresources/information-property-list/itsappusesnonexemptencryption"
SKIP_SOURCE = {".git", "Library", "Temp", "Obj", "Logs", "node_modules", "Pods", "DerivedData", "__pycache__"}
PURPOSES = {
    "ThirdPartyAdvertising", "DeveloperAdvertising", "Analytics",
    "ProductPersonalization", "AppFunctionality", "Other",
}
PERMISSIONS = {
    "camera": ("NSCameraUsageDescription",),
    "microphone": ("NSMicrophoneUsageDescription",),
    "location": ("NSLocationWhenInUseUsageDescription", "NSLocationAlwaysAndWhenInUseUsageDescription"),
    "tracking": ("NSUserTrackingUsageDescription",),
}
SOURCE_INDICATORS = {
    "iap": r"UnityEngine\.Purchasing|com\.unity\.purchasing",
    "ads": r"GoogleMobileAds|UnityEngine\.Advertisements|AppLovin|IronSource",
    "analytics": r"FirebaseAnalytics|AppsFlyer|AdjustSdk|UnityEngine\.Analytics",
    "camera": r"\bWebCamTexture\b|\bAVCaptureDevice\b",
    "microphone": r"\bMicrophone\.(Start|GetPosition|devices)",
}


def domain_valid(value):
    if not isinstance(value, str) or len(value) > 253:
        return False
    if "://" in value:
        # Vendor manifests also use absolute HTTPS domain URLs. TN3181 excludes
        # path/query components and trailing slashes; keep those checks strict.
        try:
            parsed = urlsplit(value)
            if (parsed.scheme not in {"http", "https"} or parsed.path or parsed.query
                    or parsed.fragment or parsed.username or parsed.password or parsed.port):
                return False
            value = parsed.hostname or ""
        except ValueError:
            return False
    labels = value.rstrip(".").split(".")
    return len(labels) >= 2 and all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in labels
    )


def inspect_manifest(path, inputs):
    findings = []

    def invalid(message):
        findings.append(check(
            "privacy.manifest_structure", "fail", path, message,
            "Correct this manifest using the Apple field definitions.", PRIVACY_DOC,
        ))

    try:
        content = plistlib.loads(read_bytes(path, inputs))
        if not isinstance(content, dict):
            raise ValueError("The manifest root must be a dictionary.")
    except (OSError, ValueError, ExpatError, plistlib.InvalidFileException) as error:
        invalid("Cannot parse the privacy manifest: " + str(error))
        return findings
    tracking = content.get("NSPrivacyTracking", False)
    if type(tracking) is not bool:
        invalid("NSPrivacyTracking must be a Boolean.")
    domains = content.get("NSPrivacyTrackingDomains", [])
    if not isinstance(domains, list) or not all(domain_valid(value) for value in domains):
        invalid("NSPrivacyTrackingDomains must contain domain names.")
        domains = []
    if tracking is True and not domains:
        invalid("Tracking is enabled but no tracking domain is declared.")
    if domains and tracking is not True:
        invalid("Tracking domains are declared while tracking is disabled.")

    collected = content.get("NSPrivacyCollectedDataTypes", [])
    if not isinstance(collected, list):
        invalid("NSPrivacyCollectedDataTypes must be an array.")
        collected = []
    for index, entry in enumerate(collected):
        label = "Collected data entry " + str(index)
        if not isinstance(entry, dict):
            invalid(label + " must be a dictionary.")
            continue
        datatype = entry.get("NSPrivacyCollectedDataType")
        if not isinstance(datatype, str) or not datatype:
            invalid(label + " requires a data type.")
        for key in ("NSPrivacyCollectedDataTypeLinked", "NSPrivacyCollectedDataTypeTracking"):
            if type(entry.get(key)) is not bool:
                invalid(label + " requires Boolean " + key + ".")
        purposes = entry.get("NSPrivacyCollectedDataTypePurposes")
        permitted = {"NSPrivacyCollectedDataTypePurpose" + purpose for purpose in PURPOSES}
        if not isinstance(purposes, list) or not purposes or any(
            not isinstance(purpose, str) or purpose not in permitted for purpose in purposes
        ):
            invalid(label + " requires valid collection purposes.")
        if entry.get("NSPrivacyCollectedDataTypeTracking") is True and tracking is not True:
            findings.append(check(
                "privacy.tracking_consistency", "review", str(path) + "#" + str(index),
                "A collected data type is marked for tracking while top-level tracking is disabled.",
                "Verify the SDK's and app's actual tracking declarations.", PRIVACY_DOC,
            ))

    apis = content.get("NSPrivacyAccessedAPITypes")
    if "NSPrivacyAccessedAPITypes" in content:
        if not isinstance(apis, list) or not apis:
            invalid("NSPrivacyAccessedAPITypes requires a nonempty array when present.")
            apis = []
        for index, entry in enumerate(apis):
            label = "Required-reason API entry " + str(index)
            if not isinstance(entry, dict):
                invalid(label + " must be a dictionary.")
                continue
            category = entry.get("NSPrivacyAccessedAPIType")
            reasons = entry.get("NSPrivacyAccessedAPITypeReasons")
            if not isinstance(category, str) or not category:
                invalid(label + " requires an API category.")
            if not isinstance(reasons, list) or not reasons or any(
                not isinstance(reason, str) or not reason.strip() for reason in reasons
            ):
                invalid(label + " requires nonempty reason codes.")
    if not any(item["status"] == "fail" for item in findings):
        findings.append(check(
            "privacy.manifest_structure", "pass", path,
            "Manifest structure checked. Data-type enumeration and reason-code applicability require review.",
            source=PRIVACY_DOC,
        ))
    return findings


def inspect_info(path, role, config, inputs, compiled_available=False):
    findings = []
    try:
        info = plistlib.loads(read_bytes(path, inputs))
        if not isinstance(info, dict):
            raise ValueError("Info.plist root must be a dictionary.")
    except (OSError, ValueError, ExpatError, plistlib.InvalidFileException) as error:
        return [check("ios.info", "fail", path, "Cannot parse Info.plist: " + str(error))], {}
    failure_status = "review"
    if role == "built_app":
        failure_status = "fail"
    elif compiled_available:
        failure_status = "not_checked"
    expected = config.get("app", {})
    keys = {
        "bundle_id": "CFBundleIdentifier",
        "version": "CFBundleShortVersionString",
        "build": "CFBundleVersion",
    }
    for field, key in keys.items():
        actual = info.get(key)
        subject = str(path) + "/" + key
        if not isinstance(actual, str) or not actual:
            findings.append(check("ios.identity", failure_status, subject,
                                  "Missing or invalid identity value.", source=IDENTITY_DOC))
            continue
        if "$(" in actual or ("$" + "{") in actual:
            findings.append(check(
                "ios.identity", failure_status, subject,
                "The value still contains an Xcode build variable.",
                "Verify the resolved value in the compiled app.", IDENTITY_DOC,
            ))
            continue
        if field == "bundle_id" and not re.fullmatch(r"[A-Za-z0-9.-]+", actual):
            findings.append(check("ios.identity", failure_status, subject,
                                  "Invalid Bundle ID characters.", source=IDENTITY_DOC))
        wanted = expected.get(field)
        if not wanted:
            findings.append(check(
                "ios.identity", "review", subject,
                "The expected submitted value was not provided.",
                "Confirm the App Store Connect value.", IDENTITY_DOC, {"actual": actual},
            ))
            continue
        actual_comparison = actual
        expected_comparison = wanted
        if field == "bundle_id":
            actual_comparison = actual.casefold()
            expected_comparison = wanted.casefold()
        status = "pass"
        if actual_comparison != expected_comparison:
            status = failure_status
        findings.append(check(
            "ios.identity", status, subject, "Compared with the submitted app identity.",
            "Align the project, compiled app and App Store Connect record.",
            IDENTITY_DOC, {"actual": actual, "expected": wanted},
        ))

    for feature, keys in PERMISSIONS.items():
        if config.get("features", {}).get(feature) is not True:
            continue
        present = [
            key for key in keys if isinstance(info.get(key), str) and info[key].strip()
        ]
        status = "pass"
        if not present:
            status = failure_status
        findings.append(check(
            "ios.permission_description", status, str(path) + "/" + feature,
            "Purpose-string presence checked for the declared feature.",
            "Add a specific explanation and verify the real permission flow.",
            "https://developer.apple.com/app-store/review/guidelines/#privacy",
            {"present_keys": present},
        ))
    encryption = info.get("ITSAppUsesNonExemptEncryption")
    if type(encryption) is not bool:
        findings.append(check(
            "ios.export_declaration", failure_status if role != "built_app" else "review", path,
            "The encryption declaration needs confirmation in App Store Connect.",
            "Answer the export questionnaire or set the correctly determined Boolean value.",
            EXPORT_DOC,
        ))
    security = info.get("NSAppTransportSecurity", {})
    if not isinstance(security, dict):
        findings.append(check(
            "ios.transport_security", failure_status, path,
            "NSAppTransportSecurity must be a dictionary.",
        ))
    elif security.get("NSAllowsArbitraryLoads") is True:
        findings.append(check(
            "ios.transport_security", failure_status if role != "built_app" else "review", path,
            "App Transport Security permits arbitrary loads.",
            "Confirm the necessity and scope of the exception.",
        ))
    return findings, info


def inspect_unity_settings(path, text, config):
    observed = {}
    for field, pattern in {
        "bundle_id": r"(?m)^[ \t]+applicationIdentifier:[ \t]*\n(?:[ \t]{4,}[^\n]*\n)*?[ \t]{4,}iPhone:[ \t]*([^\r\n]+)",
        "version": r"(?m)^[ \t]*bundleVersion:[ \t]*([^\r\n]+)",
        "build": r"(?m)^[ \t]*iPhoneBuildNumber:[ \t]*([^\r\n]+)",
    }.items():
        match = re.search(pattern, text)
        if match:
            observed[field] = match.group(1).strip().strip("\"'")
    findings = []
    for field, actual in observed.items():
        expected = config.get("app", {}).get(field)
        if not expected:
            continue
        status = "pass"
        left, right = actual, expected
        if field == "bundle_id":
            left, right = left.casefold(), right.casefold()
        if left != right:
            status = "not_checked"
        findings.append(check(
            "unity.settings_identity", status, str(path) + "/" + field,
            "Compared the Unity iOS setting with the declared submission.",
            "Confirm build-time overrides and the final compiled app.",
            details={"actual": actual, "expected": expected},
        ))
    return findings


def inspect_source(project, config, inputs):
    findings = []
    markers = config.get("reference_markers", [])
    roots = [project / "Assets", project / "ProjectSettings", project / "Packages"]
    roots = [root for root in roots if root.is_dir()]
    if not roots:
        findings.append(check("unity.source", "not_checked", project,
                              "Unity source folders were not found in this scan root."))
    for root in roots:
        for path in walk_files(root, SKIP_SOURCE):
            if path.suffix.lower() not in {".cs", ".m", ".mm", ".swift", ".plist", ".asset", ".json", ".txt"}:
                continue
            if path.stat().st_size > 2 * 1024 * 1024:
                findings.append(check("source.size", "not_checked", path,
                                      "Source file exceeds the 2 MiB text scan limit."))
                continue
            try:
                if path.suffix.lower() == ".plist":
                    data = read_bytes(path, inputs)
                    if data.startswith(b"bplist00"):
                        text = plistlib.dumps(plistlib.loads(data), fmt=plistlib.FMT_XML).decode("utf-8")
                    else:
                        text = read_text(path, inputs)
                else:
                    text = read_text(path, inputs)
            except (OSError, ValueError, ExpatError, plistlib.InvalidFileException) as error:
                findings.append(check("source.read", "review", path,
                                      "Source could not be read: " + str(error)))
                continue
            if path == project / "ProjectSettings/ProjectSettings.asset":
                findings.extend(inspect_unity_settings(path, text, config))
            indicators = [name for name, pattern in SOURCE_INDICATORS.items() if re.search(pattern, text)]
            if indicators:
                findings.append(check(
                    "source.indicators", "not_checked", path,
                    "Source indicators found. Confirm the features in the audit configuration.",
                    details={"features": indicators},
                ))
            for marker in markers:
                match = re.search(re.escape(marker), text, re.IGNORECASE)
                if match:
                    findings.append(check(
                        "source.reference_marker", "review", path,
                        "A configured reference or old-product marker remains in source.",
                        "Confirm whether this text or configuration ships in the app.",
                        details={"marker": marker, "line": text.count("\n", 0, match.start()) + 1},
                    ))
    return findings


def localized_name(path, inputs):
    data = read_bytes(path, inputs)
    try:
        fields = plistlib.loads(data)
    except (ValueError, ExpatError, plistlib.InvalidFileException):
        utility = shutil.which("plutil")
        if not utility:
            raise ValueError("OpenStep InfoPlist.strings requires native plutil or manual verification.")
        converted = subprocess.run(
            [utility, "-convert", "json", "-o", "-", "--", str(path)],
            capture_output=True, text=True, timeout=5, check=False,
        )
        if converted.returncode:
            raise ValueError("The localized name file could not be parsed.")
        fields = json.loads(converted.stdout)
    if not isinstance(fields, dict):
        raise ValueError("Localized app information must be a dictionary.")
    value = fields.get("CFBundleDisplayName") or fields.get("CFBundleName")
    if value is not None and not isinstance(value, str):
        raise ValueError("The localized app name must be a string.")
    return value


def inspect_ios(project, config, base, inputs):
    findings = inspect_source(project, config, inputs)
    info_records = {}
    built_app = None
    if config.get("built_app"):
        built_app = resolve_path(config["built_app"], base)
    elif project.suffix in {".app", ".xcarchive"}:
        built_app = project
    if built_app and built_app.suffix == ".xcarchive" and built_app.is_dir():
        candidates = sorted((built_app / "Products/Applications").glob("*.app"))
        if len(candidates) != 1:
            raise ValueError("Select a specific built_app when an archive contains multiple or no apps.")
        built_app = candidates[0]
    native_roots = []
    if config.get("exported_project"):
        native_roots.append(("exported_project", resolve_path(config["exported_project"], base)))
    elif (project / "Info.plist").is_file() and project != built_app:
        native_roots.append(("exported_project", project))
    if built_app:
        native_roots.append(("built_app", built_app))
    else:
        findings.append(check(
            "ios.compiled_app", "review", project,
            "A compiled .app or .xcarchive was not provided.",
            "Inspect the compiled artifact after Unity's export and Xcode processing.",
        ))
    manifests_seen = set()
    for role, root in native_roots:
        if not root.is_dir():
            findings.append(check("ios.artifact", "review", root,
                                  "The supplied native artifact directory is unavailable."))
            continue
        path = root / "Info.plist"
        if not path.is_file():
            status = "review"
            if role == "built_app":
                status = "fail"
            findings.append(check("ios.info", status, path, "Main app Info.plist was not found."))
        else:
            compiled_available = bool(built_app and (built_app / "Info.plist").is_file())
            checked, info = inspect_info(path, role, config, inputs, compiled_available)
            findings.extend(checked)
            info_records[role] = info
            if role == "built_app":
                executable = info.get("CFBundleExecutable")
                if not isinstance(executable, str) or "/" in executable or "\\" in executable or not (root / executable).is_file():
                    findings.append(check(
                        "ios.executable", "fail", root,
                        "The compiled app executable is missing.",
                        "Provide the actual compiled application bundle.",
                    ))
        if role == "built_app":
            for localized in sorted(root.glob("*.lproj/InfoPlist.strings")):
                try:
                    name = localized_name(localized, inputs)
                    if name:
                        locale = localized.parent.stem
                        info_records.setdefault("localized_names", {})[locale] = name
                except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                    findings.append(check(
                        "ios.localized_name", "review", localized,
                        "Localized app information needs verification: " + str(error),
                    ))
        for file in walk_files(root, {".git", "DerivedData", "__pycache__"}):
            if role == "built_app":
                inputs[str(file)] = file_hash(file)
            if file.name == "PrivacyInfo.xcprivacy" and file.resolve() not in manifests_seen:
                manifests_seen.add(file.resolve())
                findings.extend(inspect_manifest(file, inputs))
        if role == "built_app" and (root / "Frameworks/UnityFramework.framework").is_dir():
            unity_manifests = list((root / "Frameworks/UnityFramework.framework").rglob("PrivacyInfo.xcprivacy"))
            if not unity_manifests:
                findings.append(check(
                    "privacy.unity_manifest", "fail", root / "Frameworks/UnityFramework.framework",
                    "The bundled UnityFramework has no privacy manifest.",
                    "Use a supported Unity export and verify its packaged SDK manifest.",
                    "https://developer.apple.com/support/third-party-SDK-requirements/",
                ))
    if not manifests_seen:
        findings.append(check(
            "privacy.manifest_coverage", "review", project,
            "No packaged privacy manifests were available for validation.",
            "Inspect the final app and its bundled SDK resources.", PRIVACY_DOC,
        ))
    return findings, info_records, built_app
