import copy
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools"))
import update_skill as updater  # noqa: E402
from build_release import build_release  # noqa: E402


class SkillUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="skill-update-test-")
        self.addCleanup(self.temporary.cleanup)
        self.environment = patch.dict(os.environ, {"UNITY_IOS_REVIEW_AUTO_UPDATE": "1"})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.base = Path(self.temporary.name)
        self.source = self.base / "source"
        self.target = self.base / updater.SKILL_NAME
        self.state = self.base / "state"
        self.make_source("1.2.0")
        manifest, data = self.package()
        self.target.mkdir()
        updater.unpack_package(manifest, data, self.target)
        self.make_source("1.3.0")
        self.manifest, self.archive = self.package()
        self.requests = []

    def make_source(self, version):
        (self.source / "scripts").mkdir(parents=True, exist_ok=True)
        (self.source / "SKILL.md").write_text(
            "---\nname: " + updater.SKILL_NAME + "\nmetadata:\n  version: \"" + version + "\"\n---\n",
        )
        (self.source / "LICENSE").write_text("Fixture license\n")
        (self.source / "README.md").write_text("Fixture documentation\n")
        for name in ("update_skill.py", "audit_release.py"):
            (self.source / "scripts" / name).write_text("VERSION = " + repr(version) + "\n")

    def package(self):
        archive, manifest = build_release(self.source, self.base / "dist")
        return json.loads(manifest.read_text()), archive.read_bytes()

    def asset(self, name, data):
        return {
            "name": name,
            "browser_download_url": "https://github.com/" + updater.REPOSITORY + "/releases/download/v" + self.manifest["version"] + "/" + name,
            "digest": "sha256:" + updater.sha256(data),
        }

    def fetch(self, url, limit):
        self.requests.append(url)
        manifest_data = json.dumps(self.manifest).encode()
        archive_name = self.manifest["archive"]
        if url == updater.API_URL:
            data = json.dumps({
                "tag_name": "v" + self.manifest["version"], "draft": False, "prerelease": False,
                "assets": [self.asset("release-manifest.json", manifest_data), self.asset(archive_name, self.archive)],
            }).encode()
        elif url.endswith("/release-manifest.json"):
            data = manifest_data
        elif url.endswith("/" + archive_name):
            data = self.archive
        else:
            self.fail("Unexpected request: " + url)
        self.assertLessEqual(len(data), limit)
        return data

    def update(self, **kwargs):
        return updater.run_update(self.target, self.state, fetch=self.fetch, **kwargs)

    def test_new_release_is_installed_with_previous_version_backup(self):
        result = self.update()
        self.assertEqual(result["status"], "updated")
        self.assertEqual(updater.skill_version(self.target), "1.3.0")
        self.assertEqual(updater.skill_version(Path(result["backup"])), "1.2.0")
        self.assertEqual(updater.local_snapshot(self.target), self.manifest["files"])
        self.assertFalse((self.state / "lock").exists())

    def test_check_only_does_not_download_or_install_the_archive(self):
        before = updater.inventory(self.target)
        self.assertEqual(self.update(check_only=True)["status"], "available")
        self.assertEqual(updater.inventory(self.target), before)
        self.assertEqual(self.requests, [updater.API_URL])

    def test_auto_checks_are_cached_for_24_hours(self):
        self.assertEqual(self.update(auto=True, now=100000)["status"], "updated")
        self.requests.clear()
        self.assertEqual(self.update(auto=True, now=100001)["status"], "cached")
        self.assertEqual(self.requests, [])
        self.assertEqual(self.update(auto=True, now=100000 + updater.CHECK_INTERVAL)["status"], "current")

    def test_disabled_auto_update_performs_no_request_or_mutation(self):
        with patch.dict(os.environ, {"UNITY_IOS_REVIEW_AUTO_UPDATE": "0"}):
            self.assertEqual(self.update(auto=True)["status"], "disabled")
        self.assertEqual(self.requests, [])
        self.assertFalse(self.state.exists())

    def test_network_failure_retains_current_and_caches_the_attempt(self):
        before = updater.inventory(self.target)
        with self.assertRaises(OSError):
            updater.run_update(self.target, self.state, auto=True, now=100000,
                               fetch=lambda *_: (_ for _ in ()).throw(OSError("Offline")))
        self.assertEqual(updater.inventory(self.target), before)
        self.assertEqual(self.update(auto=True, now=100001)["status"], "cached")
        self.assertFalse((self.state / "lock").exists())

    def test_modified_files_are_preserved_until_explicit_replacement(self):
        path = self.target / "references/custom.md"
        path.parent.mkdir()
        path.write_text("User instructions")
        with self.assertRaisesRegex(updater.UpdateError, "modified"):
            self.update()
        self.assertEqual(path.read_text(), "User instructions")
        self.assertEqual(self.requests, [])
        result = self.update(replace_local=True)
        self.assertEqual(result["status"], "updated")
        self.assertTrue((Path(result["backup"]) / "references/custom.md").exists())

    def test_missing_install_record_requires_explicit_replacement(self):
        (self.target / updater.INSTALL_RECORD).unlink()
        with self.assertRaisesRegex(updater.UpdateError, "install record"):
            self.update()
        self.assertEqual(updater.skill_version(self.target), "1.2.0")

    def test_git_checkout_never_gets_replaced(self):
        (self.target / ".git").mkdir()
        self.assertEqual(self.update(auto=True)["status"], "development_checkout")
        with self.assertRaisesRegex(updater.UpdateError, "Git checkout"):
            self.update(replace_local=True)

    def test_same_or_newer_local_version_never_downgrades(self):
        self.make_source("1.1.0")
        self.manifest, self.archive = self.package()
        self.assertEqual(self.update()["status"], "current")
        self.assertEqual(self.requests, [updater.API_URL])
        self.assertEqual(updater.skill_version(self.target), "1.2.0")

    def test_archive_checksum_mismatch_leaves_original_intact(self):
        self.manifest["sha256"] = "0" * 64
        with self.assertRaisesRegex(updater.UpdateError, "checksum"):
            self.update()
        self.assertEqual(updater.skill_version(self.target), "1.2.0")

    def test_github_asset_digest_is_checked(self):
        asset = self.asset("example", b"expected")
        with self.assertRaisesRegex(updater.UpdateError, "GitHub asset digest"):
            updater.verify_asset(b"different", asset)

    def test_nonstable_versions_and_prereleases_are_rejected(self):
        for value in ("1.0.0-beta", "01.2.3", "v1.2.0", "1.2", "../../x", None):
            with self.subTest(value=value), self.assertRaises(updater.UpdateError):
                updater.version_tuple(value)
        for flag in ("draft", "prerelease"):
            release = json.loads(self.fetch(updater.API_URL, 1024 * 1024))
            release[flag] = True
            with self.assertRaises(updater.UpdateError):
                updater.latest_release(lambda *_: json.dumps(release).encode())

    def test_release_asset_cannot_point_to_another_repository(self):
        release = json.loads(self.fetch(updater.API_URL, 1024 * 1024))
        release["assets"][0]["browser_download_url"] = "https://example.org/manifest.json"
        with self.assertRaises(updater.UpdateError):
            updater.latest_release(lambda *_: json.dumps(release).encode())

    def test_path_traversal_absolute_and_windows_paths_are_rejected(self):
        for value in ("../outside.py", "/outside.py", "scripts/../outside.py", "scripts\\outside.py", "C:/outside.py"):
            with self.subTest(value=value), self.assertRaises(updater.UpdateError):
                updater.safe_relative(value)

    def rewrite_zip(self, transform):
        stream = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.archive)) as source, zipfile.ZipFile(stream, "w") as target:
            for index, entry in enumerate(source.infolist()):
                contents = source.read(entry)
                entry = copy.copy(entry)
                entry, contents = transform(index, entry, contents)
                target.writestr(entry, contents)
        return stream.getvalue()

    def test_symlinks_in_zip_are_rejected(self):
        def transform(index, entry, contents):
            if index == 0:
                entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            return entry, contents
        data = self.rewrite_zip(transform)
        with self.assertRaisesRegex(updater.UpdateError, "regular files"):
            updater.unpack_package(self.manifest, data, self.base / "staged")

    def test_zip_path_traversal_is_rejected_before_writing(self):
        def transform(index, entry, contents):
            if index == 0:
                entry.filename = updater.SKILL_NAME + "/../outside"
            return entry, contents
        data = self.rewrite_zip(transform)
        with self.assertRaises(updater.UpdateError):
            updater.unpack_package(self.manifest, data, self.base / "staged")
        self.assertFalse((self.base / "outside").exists())

    def test_modified_file_inside_archive_is_rejected(self):
        def transform(index, entry, contents):
            return entry, b"tampered" if entry.filename.endswith("SKILL.md") else contents
        data = self.rewrite_zip(transform)
        with self.assertRaisesRegex(updater.UpdateError, "file checksum"):
            updater.unpack_package(self.manifest, data, self.base / "staged")

    def test_invalid_candidate_python_is_rejected_before_replacement(self):
        (self.source / "scripts/update_skill.py").write_text("def invalid(\n")
        self.manifest, self.archive = self.package()
        with self.assertRaises(SyntaxError):
            self.update()
        self.assertEqual(updater.skill_version(self.target), "1.2.0")

    def test_failed_directory_swap_restores_previous_install(self):
        replace = os.replace

        def fail_candidate(source, destination):
            if Path(source).name == updater.SKILL_NAME and Path(destination) == self.target:
                raise OSError("Simulated replacement failure")
            return replace(source, destination)

        with patch("update_skill.os.replace", side_effect=fail_candidate), self.assertRaises(OSError):
            self.update()
        self.assertEqual(updater.skill_version(self.target), "1.2.0")
        self.assertEqual(updater.local_snapshot(self.target)["SKILL.md"], updater.sha256((self.target / "SKILL.md").read_bytes()))

    def test_local_edit_during_download_cancels_the_update(self):
        def changed_fetch(url, limit):
            if url == updater.API_URL:
                (self.target / "README.md").write_text("Concurrent edit")
            return self.fetch(url, limit)
        with self.assertRaisesRegex(updater.UpdateError, "changed during"):
            updater.run_update(self.target, self.state, fetch=changed_fetch)
        self.assertEqual((self.target / "README.md").read_text(), "Concurrent edit")
        self.assertEqual(updater.skill_version(self.target), "1.2.0")

    def test_live_update_lock_is_respected(self):
        with updater.UpdateLock(self.state), self.assertRaisesRegex(updater.UpdateError, "Another update"):
            self.update()
        self.assertEqual(self.requests, [])

    def test_release_build_is_reproducible_and_excludes_development_files(self):
        (self.source / "tests").mkdir()
        (self.source / "tests/private.txt").write_text("Not packaged")
        first_manifest, first_archive = self.package()
        second_manifest, second_archive = self.package()
        self.assertEqual(first_manifest, second_manifest)
        self.assertEqual(first_archive, second_archive)
        self.assertNotIn("tests/private.txt", first_manifest["files"])

    def test_initial_install_into_missing_target(self):
        import shutil
        shutil.rmtree(self.target)
        result = self.update()
        self.assertEqual(result["status"], "updated")
        self.assertIsNone(result["backup"])
        self.assertEqual(updater.skill_version(self.target), "1.3.0")

    def test_duplicate_json_keys_are_rejected(self):
        with self.assertRaises(updater.UpdateError):
            updater.json_object(b'{"version": "1.0.0", "version": "1.1.0"}')


class ReleaseArtifactTests(unittest.TestCase):
    def test_repository_release_roundtrip(self):
        with tempfile.TemporaryDirectory(prefix="release-artifact-test-") as temporary:
            base = Path(temporary)
            archive, manifest = build_release(ROOT, base / "dist")
            record = updater.validate_record(json.loads(manifest.read_text()))
            updater.unpack_package(record, archive.read_bytes(), base / "installed")
            self.assertEqual(updater.local_snapshot(base / "installed"), record["files"])


class AuditUpdateEntryTests(unittest.TestCase):
    def test_successful_update_restarts_before_helper_imports(self):
        from audit_release import update_before_imports
        completed = type("Completed", (), {
            "returncode": 0, "stdout": '{"status":"updated","latest":"1.3.0"}', "stderr": "",
        })()
        with patch.dict(os.environ, {"UNITY_IOS_REVIEW_AUTO_UPDATE": "1"}, clear=True), \
                patch("sys.argv", ["audit_release.py", "--project", "/fixture"]), \
                patch("audit_release.subprocess.run", return_value=completed), \
                patch("audit_release.os.execv") as restart, patch("sys.stderr", io.StringIO()):
            update_before_imports()
            restart.assert_called_once()
            self.assertIn("--project", restart.call_args.args[1])
            self.assertEqual(os.environ["UNITY_IOS_REVIEW_SKIP_UPDATE"], "1")

    def test_update_errors_leave_audit_available(self):
        from audit_release import update_before_imports
        with patch.dict(os.environ, {"UNITY_IOS_REVIEW_AUTO_UPDATE": "1"}, clear=True), \
                patch("sys.argv", ["audit_release.py", "--project", "/fixture"]), \
                patch("audit_release.subprocess.run", side_effect=OSError("Offline")), \
                patch("audit_release.os.execv") as restart, patch("sys.stderr", io.StringIO()) as messages:
            update_before_imports()
            restart.assert_not_called()
            self.assertIn("using the installed version", messages.getvalue())

    def test_help_does_not_trigger_update_network_access(self):
        from audit_release import update_before_imports
        with patch.dict(os.environ, {"UNITY_IOS_REVIEW_AUTO_UPDATE": "1"}, clear=True), \
                patch("sys.argv", ["audit_release.py", "--help"]), \
                patch("audit_release.subprocess.run") as launch:
            update_before_imports()
            launch.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
