import copy
import json
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.dont_write_bytecode = True
WORKSPACE = Path(__file__).resolve().parents[1]
SKILL = WORKSPACE
os.environ["UNITY_IOS_REVIEW_AUTO_UPDATE"] = "0"
SCRIPT = SKILL / "scripts/audit_release.py"
sys.path.insert(0, str(SKILL / "scripts"))
from audit_release import CORE_MANUAL_CHECKS, FEATURES, version as skill_version  # noqa: E402
from inspect_listing import inspect_url  # noqa: E402


class ReleaseAuditTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="audit-test-")
        self.root = Path(self.temporary.name)
        self.project = self.root / "Unity Project"
        (self.project / "Assets/Scripts").mkdir(parents=True)
        (self.project / "ProjectSettings").mkdir()
        (self.project / "Assets/Scripts/Main.cs").write_text("public class Main {}\n")
        (self.project / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 6000.0.0f1\n")
        (self.project / "ProjectSettings/ProjectSettings.asset").write_text(
            "PlayerSettings:\n"
            "  bundleVersion: 1.0.0\n"
            "  iPhoneBuildNumber: 1\n"
            "  applicationIdentifier:\n"
            "    Android: com.studio.androidgame\n"
            "    iPhone: com.studio.gardenroute\n"
        )
        self.exported = self.project / "Build/iOS"
        self.exported.mkdir(parents=True)
        self.app = self.project / "Build/Game.xcarchive/Products/Applications/GardenRoute.app"
        self.app.mkdir(parents=True)
        self.info = {
            "CFBundleIdentifier": "com.studio.gardenroute",
            "CFBundleShortVersionString": "1.0.0",
            "CFBundleVersion": "1",
            "CFBundleName": "GardenRoute",
            "CFBundleDisplayName": "GardenRoute",
            "CFBundleExecutable": "GardenRoute",
            "ITSAppUsesNonExemptEncryption": False,
        }
        self.write_info()
        (self.exported / "Info.plist").write_bytes(plistlib.dumps(self.info))
        (self.app / "GardenRoute").write_bytes(b"fixture executable")
        self.manifest = self.app / "Frameworks/UnityFramework.framework/PrivacyInfo.xcprivacy"
        self.manifest.parent.mkdir(parents=True)
        self.manifest.write_bytes(plistlib.dumps({
            "NSPrivacyTracking": False, "NSPrivacyCollectedDataTypes": [],
        }))
        self.config = {
            "app": {
                "apple_id": "123", "bundle_id": "com.studio.gardenroute",
                "version": "1.0.0", "build": "1", "sku": "garden-001",
                "primary_locale": "en-US",
            },
            "exported_project": "Build/iOS",
            "built_app": "Build/Game.xcarchive",
            "metadata": {"en-US": {
                "name": "GardenRoute", "subtitle": "Quiet paths grow",
                "description": "Arrange pathways beside tiny ponds while growing a peaceful miniature garden.",
                "keywords": "botany,calm,logic",
                "support_url": "https://gardenroute.dev/support",
                "privacy_url": "https://gardenroute.dev/privacy",
            }},
            "competitors": [{
                "app_id": "789",
                "source_url": "https://apps.apple.com/us/app/id789",
                "observed_on": date.today().isoformat(),
                "metadata": {"en-US": {
                    "name": "CosmicSmith", "subtitle": "Orbit worlds await",
                    "description": "Explore distant galaxies and defend starships against incoming fleets from space.",
                    "keywords": None,
                }},
            }],
            "asset_scope": "none",
            "asset_pairs": [],
            "sku_inventory": [
                {"apple_id": "123", "sku": "garden-001"},
                {"apple_id": "456", "sku": "another-001"},
            ],
            "features": {feature: False for feature in FEATURES},
            "manual": {"fingerprint": "", "checked_on": "", "checks": {}},
        }
        self.config_path = self.project / "release-audit.json"
        self.output = self.root / "review output"

    def tearDown(self):
        self.temporary.cleanup()

    def write_info(self):
        (self.app / "Info.plist").write_bytes(plistlib.dumps(self.info))

    def command(self):
        return [
            sys.executable, str(SCRIPT), "--project", str(self.project),
            "--config", str(self.config_path), "--output", str(self.output),
        ]

    def audit(self):
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")
        result = subprocess.run(self.command(), capture_output=True, text=True, timeout=30)
        self.assertNotIn("Traceback", result.stderr)
        if result.returncode == 1:
            return result.returncode, json.loads(result.stderr), None
        self.assertEqual(result.stderr, "")
        summary = json.loads(result.stdout)
        directory = Path(summary["report"])
        report = json.loads((directory / "audit.json").read_text())
        self.assertTrue((directory / "audit.md").is_file())
        self.assertEqual(report["summary"]["exit_code"], result.returncode)
        return result.returncode, report, directory

    def attest(self):
        _, report, _ = self.audit()
        names = set(CORE_MANUAL_CHECKS)
        if self.config.get("asset_pairs"):
            names.add("asset_delivery")
        self.config["manual"] = {
            "fingerprint": report["fingerprint"],
            "checked_on": date.today().isoformat(),
            "checks": {name: {"status": "pass", "evidence": "Fixture evidence " + name} for name in names},
        }

    def test_missing_manual_evidence_is_incomplete(self):
        code, report, _ = self.audit()
        self.assertEqual(code, 3)
        self.assertEqual(report["skill_version"], skill_version())
        self.assertTrue(any(item["id"] == "manual.game_experience" and item["status"] == "review" for item in report["checks"]))

    def test_attestation_roundtrip_and_hidden_keyword_gap(self):
        self.attest()
        code, report, _ = self.audit()
        self.assertEqual(code, 0, report["checks"])
        unavailable = [item for item in report["checks"] if item["id"] == "comparison.unavailable"]
        self.assertTrue(any("keywords" in item["subject"] for item in unavailable))
        self.assertTrue(all(item["status"] == "not_checked" for item in unavailable))
        unity = [item for item in report["checks"] if item["id"] == "unity.settings_identity"]
        self.assertEqual(len(unity), 3)
        self.assertTrue(all(item["status"] == "pass" for item in unity))

    def test_changed_app_resource_invalidates_manual_pass(self):
        self.attest()
        code, previous, _ = self.audit()
        self.assertEqual(code, 0)
        (self.app / "new-resource.bin").write_bytes(b"changed packaged resource")
        code, report, _ = self.audit()
        self.assertEqual(code, 3)
        self.assertNotEqual(previous["fingerprint"], report["fingerprint"])
        self.assertTrue(any(item["id"] == "manual.content_rights" and item["status"] == "review" for item in report["checks"]))

    def test_metadata_failures_are_kept_per_field_and_locale(self):
        self.config["metadata"]["en-US"]["name"] = "A garden name that is much longer than thirty characters"
        self.config["metadata"]["en-US"]["subtitle"] = "A subtitle that is much longer than thirty characters"
        self.config["metadata"]["en-GB"] = copy.deepcopy(self.config["metadata"]["en-US"])
        code, report, directory = self.audit()
        self.assertEqual(code, 2)
        matches = [item for item in report["checks"] if item["id"] == "metadata.length" and item["status"] == "fail"]
        self.assertEqual(len(matches), 4)
        self.assertEqual(len({item["subject"] for item in matches}), 4)
        self.assertTrue(all(item["message"] and item["fix"] for item in matches))
        markdown = (directory / "audit.md").read_text()
        self.assertEqual(markdown.count("| fail | metadata.length |"), 4)

    def test_equal_and_different_asset_md5(self):
        current = self.project / "Assets/current.bin"
        reference = self.project / "reference.bin"
        current.write_bytes(b"same asset")
        reference.write_bytes(b"same asset")
        self.config["asset_scope"] = "complete"
        self.config["asset_pairs"] = [{"current": "Assets/current.bin", "reference": "reference.bin"}]
        code, report, _ = self.audit()
        self.assertEqual(code, 2)
        asset = next(item for item in report["checks"] if item["id"] == "assets.md5")
        self.assertEqual(asset["details"]["current_md5"], asset["details"]["reference_md5"])
        current.write_bytes(b"independently replaced asset")
        self.attest()
        code, report, _ = self.audit()
        self.assertEqual(code, 0)
        asset = next(item for item in report["checks"] if item["id"] == "assets.md5")
        self.assertEqual(asset["status"], "pass")
        self.assertNotEqual(asset["details"]["current_md5"], asset["details"]["reference_md5"])

    def test_missing_asset_reference_is_review(self):
        self.config["asset_scope"] = "complete"
        self.config["asset_pairs"] = [{"current": "missing.png", "reference": "also-missing.png"}]
        code, report, _ = self.audit()
        self.assertEqual(code, 3)
        self.assertTrue(any(item["id"] == "assets.md5" and item["status"] == "review" for item in report["checks"]))

    def test_invalid_manifest_shapes_and_xml_block(self):
        invalid = [
            {"NSPrivacyTracking": True, "NSPrivacyTrackingDomains": []},
            {"NSPrivacyTracking": "yes"},
            {"NSPrivacyAccessedAPITypes": []},
            {"NSPrivacyTracking": True, "NSPrivacyTrackingDomains": ["https://tracker.dev/path"]},
            {"NSPrivacyCollectedDataTypes": [{"NSPrivacyCollectedDataType": "NSPrivacyCollectedDataTypeDeviceID"}]},
            ["wrong root type"],
            b'<?xml version="1.0"?><plist><dict>',
        ]
        for value in invalid:
            with self.subTest(value=value):
                data = value if isinstance(value, bytes) else plistlib.dumps(value)
                self.manifest.write_bytes(data)
                code, report, _ = self.audit()
                self.assertEqual(code, 2)
                self.assertTrue(any(item["id"] == "privacy.manifest_structure" and item["status"] == "fail" for item in report["checks"]))

    def test_missing_unity_framework_manifest_blocks(self):
        self.manifest.unlink()
        code, report, _ = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item["id"] == "privacy.unity_manifest" for item in report["checks"]))

    def test_vendor_https_domain_urls_without_paths_are_supported(self):
        self.manifest.write_bytes(plistlib.dumps({
            "NSPrivacyTracking": True,
            "NSPrivacyTrackingDomains": ["https://consent.vendor.dev", "tracking.vendor.dev"],
        }))
        self.attest()
        code, report, _ = self.audit()
        self.assertEqual(code, 0)
        self.assertFalse(any(item["id"] == "privacy.manifest_structure" and item["status"] == "fail" for item in report["checks"]))

    def test_tracking_domain_urls_with_invalid_components_are_rejected(self):
        for domain in ("https://consent.vendor.dev/", "https://consent.vendor.dev?key=value",
                       "https://user@consent.vendor.dev", "https://consent.vendor.dev#fragment"):
            with self.subTest(domain=domain):
                self.manifest.write_bytes(plistlib.dumps({"NSPrivacyTracking": True, "NSPrivacyTrackingDomains": [domain]}))
                code, report, _ = self.audit()
                self.assertEqual(code, 2)

    def test_binary_source_plist_is_parsed_without_false_read_error(self):
        path = self.project / "Assets/Plugin/Info.plist"
        path.parent.mkdir()
        path.write_bytes(plistlib.dumps({"CFBundleName": "VendorLibrary"}, fmt=plistlib.FMT_BINARY))
        self.attest()
        code, report, _ = self.audit()
        self.assertEqual(code, 0)
        self.assertFalse(any(item["id"] == "source.read" for item in report["checks"]))

    def test_compiled_identity_mismatch_and_permissions_block(self):
        self.info["CFBundleIdentifier"] = "com.other.game"
        self.config["features"]["camera"] = True
        self.write_info()
        code, report, _ = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item["id"] == "ios.identity" and item["status"] == "fail" for item in report["checks"]))
        self.assertTrue(any(item["id"] == "ios.permission_description" and item["status"] == "fail" for item in report["checks"]))

    def test_missing_compiled_app_is_incomplete(self):
        self.config.pop("built_app")
        code, report, _ = self.audit()
        self.assertEqual(code, 3)
        self.assertTrue(any(item["id"] == "ios.compiled_app" for item in report["checks"]))

    def test_export_variables_defer_to_the_compiled_app(self):
        export = dict(self.info, CFBundleIdentifier="$(PRODUCT_BUNDLE_IDENTIFIER)")
        (self.exported / "Info.plist").write_bytes(plistlib.dumps(export))
        self.attest()
        code, report, _ = self.audit()
        self.assertEqual(code, 0)
        self.assertTrue(any(item["id"] == "ios.identity" and item["status"] == "not_checked" for item in report["checks"]))

    def test_fastlane_defaults_and_locales_remain_separate(self):
        fields = self.config.pop("metadata")["en-US"]
        directory = self.project / "metadata"
        (directory / "default").mkdir(parents=True)
        for key in ("support_url", "privacy_url"):
            (directory / (key + ".txt")).write_text(fields[key])
        for key in ("description", "keywords"):
            (directory / "default" / (key + ".txt")).write_text(fields[key])
        for locale, name in [("en-US", "GardenRoute"), ("fr-FR", "RouteJardin")]:
            (directory / locale).mkdir()
            (directory / locale / "name.txt").write_text(name)
        self.config["metadata_dir"] = "metadata"
        code, report, _ = self.audit()
        self.assertEqual(code, 3)
        self.assertEqual(report["coverage"]["locales"], ["en-US", "fr-FR"])
        self.assertFalse(any(item["id"] == "metadata.required" for item in report["checks"]))

    def test_conflicting_fastlane_aliases_require_review(self):
        fields = self.config.pop("metadata")["en-US"]
        directory = self.project / "metadata/en-US"
        directory.mkdir(parents=True)
        for key, value in fields.items():
            (directory / (key + ".txt")).write_text(value)
        (directory / "title.txt").write_text("Different Name")
        self.config["metadata_dir"] = "metadata"
        code, report, _ = self.audit()
        self.assertEqual(code, 3)
        self.assertTrue(any(item["id"] == "metadata.conflicting_files" for item in report["checks"]))

    def test_invalid_config_is_explicit_error(self):
        cases = [
            {"features": {"tracking": 0}},
            {"metadata": {"en-US": {"name": 7}}},
            {"thresholds": {"name": 101}},
            {"metadata_dir": False},
            {"manual": {"checks": {"privacy_runtime": {"status": True}}}},
            {"sku_inventory": [{"sku": 1}]},
        ]
        for replacement in cases:
            with self.subTest(replacement=replacement):
                previous = copy.deepcopy(self.config)
                self.config.update(replacement)
                code, result, _ = self.audit()
                self.assertEqual(code, 1)
                self.assertEqual(result["status"], "input_error")
                self.config = previous

    def test_duplicate_json_key_is_rejected(self):
        self.config_path.write_text('{"metadata": {}, "metadata": {}}')
        result = subprocess.run(self.command(), capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1)
        self.assertIn("repeated key", result.stderr)
        self.assertFalse(self.output.exists())

    def test_manual_fail_is_kept_even_with_wrong_fingerprint(self):
        self.config["manual"]["checks"]["device_test"] = {"status": "fail", "evidence": "Crash recording"}
        code, report, _ = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item["id"] == "manual.device_test" and item["status"] == "fail" for item in report["checks"]))

    def test_future_manual_date_is_not_accepted(self):
        self.attest()
        self.config["manual"]["checked_on"] = (date.today() + timedelta(days=1)).isoformat()
        code, report, _ = self.audit()
        self.assertEqual(code, 3)

    def test_config_inside_assets_has_no_fingerprint_cycle(self):
        self.config_path = self.project / "Assets/release-audit.json"
        self.config["built_app"] = "../Build/Game.xcarchive"
        self.config["exported_project"] = "../Build/iOS"
        self.attest()
        code, _, _ = self.audit()
        self.assertEqual(code, 0)

    def test_sku_collision_blocks_but_own_app_update_passes(self):
        self.config["sku_inventory"].append({"apple_id": "999", "sku": "garden-001"})
        code, report, _ = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item["id"] == "identity.sku" and item["status"] == "fail" for item in report["checks"]))

    def test_input_snapshot_catches_reference_marker(self):
        self.config["reference_markers"] = ["LegacyCompetitor"]
        path = self.project / "Assets/Scripts/Main.cs"
        path.write_text('public class Main { string oldName = "LegacyCompetitor"; }\n')
        code, report, _ = self.audit()
        self.assertEqual(code, 3)
        found = next(item for item in report["checks"] if item["id"] == "source.reference_marker")
        self.assertEqual(found["details"]["line"], 1)

    def test_two_runs_publish_separate_complete_reports(self):
        self.attest()
        self.config_path.write_text(json.dumps(self.config))
        first = subprocess.Popen(self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        second = subprocess.Popen(self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        first_out, first_err = first.communicate(timeout=30)
        second_out, second_err = second.communicate(timeout=30)
        self.assertEqual((first.returncode, second.returncode), (0, 0), first_err + second_err)
        directories = [Path(json.loads(text)["report"]) for text in (first_out, second_out)]
        self.assertNotEqual(*directories)
        for directory in directories:
            self.assertTrue((directory / "audit.md").is_file())
            self.assertTrue((directory / "audit.json").is_file())

    def test_unconfigured_project_produces_incomplete_report(self):
        command = [
            sys.executable, str(SCRIPT), "--project", str(self.project),
            "--output", str(self.output),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 3, result.stderr)
        directory = Path(json.loads(result.stdout)["report"])
        self.assertTrue((directory / "audit.json").is_file())

    def test_bundled_configuration_template_runs(self):
        command = [
            sys.executable, str(SCRIPT), "--project", str(self.project),
            "--config", str(SKILL / "assets/release-audit.example.json"),
            "--output", str(self.output),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 3, result.stderr)

    def test_missing_compiled_info_blocks(self):
        (self.app / "Info.plist").unlink()
        code, report, _ = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item["id"] == "ios.info" and item["status"] == "fail" for item in report["checks"]))

    def test_invalid_compiled_identifier_type_does_not_crash(self):
        self.info["CFBundleIdentifier"] = 7
        self.write_info()
        self.config["competitors"][0]["bundle_id"] = "com.example.reference"
        code, report, _ = self.audit()
        self.assertEqual(code, 2)

    def test_competitor_bundle_collision_blocks(self):
        self.config["competitors"][0]["bundle_id"] = self.info["CFBundleIdentifier"].upper()
        code, report, _ = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item["id"] == "identity.competitor_bundle" and item["status"] == "fail" for item in report["checks"]))

    def test_same_app_record_is_excluded_from_comparisons(self):
        self.config["competitors"].append({
            "app_id": self.config["app"]["apple_id"],
            "bundle_id": self.info["CFBundleIdentifier"],
            "source_url": "https://apps.apple.com/us/app/id123",
            "observed_on": date.today().isoformat(),
            "metadata": copy.deepcopy(self.config["metadata"]),
        })
        self.attest()
        code, report, _ = self.audit()
        self.assertEqual(code, 0)
        self.assertTrue(any(item["id"] == "comparison.self" for item in report["checks"]))

    def test_localized_binary_name_is_compared(self):
        folder = self.app / "en.lproj"
        folder.mkdir()
        (folder / "InfoPlist.strings").write_bytes(plistlib.dumps(
            {"CFBundleDisplayName": "CosmicSmith"}, fmt=plistlib.FMT_BINARY,
        ))
        code, report, _ = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item["id"] == "comparison.bundle_name" and item["status"] == "fail" for item in report["checks"]))

    @unittest.skipUnless(sys.platform == "darwin", "OpenStep strings require the native macOS plutil parser")
    def test_openstep_localized_name_uses_native_parser(self):
        folder = self.app / "en.lproj"
        folder.mkdir()
        (folder / "InfoPlist.strings").write_text(
            '/* Localized display name */\nCFBundleDisplayName = "CosmicSmith";\n',
        )
        code, report, _ = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item["id"] == "comparison.bundle_name" and item["status"] == "fail" for item in report["checks"]))

    def test_export_questionnaire_can_be_documented_with_bound_evidence(self):
        self.info.pop("ITSAppUsesNonExemptEncryption")
        self.write_info()
        _, report, _ = self.audit()
        entry = next(item for item in report["checks"] if item["id"] == "ios.export_declaration")
        self.attest()
        self.config["manual"]["resolutions"] = [{
            "id": entry["id"], "subject": entry["subject"], "status": "pass",
            "evidence": "Fixture App Store Connect questionnaire confirmation",
        }]
        code, report, _ = self.audit()
        self.assertEqual(code, 0)
        entry = next(item for item in report["checks"] if item["id"] == "ios.export_declaration")
        self.assertIn("manual_resolution", entry["details"])
        (self.app / "another.dat").write_bytes(b"changed build")
        code, report, _ = self.audit()
        self.assertEqual(code, 3)
        entry = next(item for item in report["checks"] if item["id"] == "ios.export_declaration")
        self.assertEqual(entry["status"], "review")

    def test_source_build_override_is_not_a_false_blocker(self):
        path = self.project / "ProjectSettings/ProjectSettings.asset"
        path.write_text(path.read_text().replace("iPhoneBuildNumber: 1", "iPhoneBuildNumber: 0"))
        self.attest()
        code, report, _ = self.audit()
        self.assertEqual(code, 0)
        self.assertTrue(any(item["id"] == "unity.settings_identity" and item["status"] == "not_checked" for item in report["checks"]))

    def test_live_url_http_findings(self):
        url = "https://gardenroute.dev/support"
        for code, expected in ((404, "fail"), (410, "fail"), (403, "review"), (429, "review")):
            with self.subTest(code=code):
                error = HTTPError(url, code, "fixture", {}, None)
                with patch("inspect_listing.urlopen", side_effect=error):
                    finding = inspect_url(url, "support", True)
                self.assertEqual(finding["status"], expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
