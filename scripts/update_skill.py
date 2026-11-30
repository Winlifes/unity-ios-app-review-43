#!/usr/bin/env python3
"""Update this Skill from its pinned GitHub repository's stable releases."""

import argparse
import ast
import hashlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from urllib.request import HTTPRedirectHandler, Request, build_opener

sys.dont_write_bytecode = True

SKILL_NAME = "unity-ios-app-review-43"
REPOSITORY = "Winlifes/" + SKILL_NAME
API_URL = "https://api.github.com/repos/" + REPOSITORY + "/releases/latest"
INSTALL_RECORD = ".skill-install.json"
CHECK_INTERVAL = 24 * 60 * 60
MAX_ARCHIVE = 8 * 1024 * 1024
MAX_EXPANDED = 16 * 1024 * 1024
MAX_FILES = 256
REQUIRED_FILES = {"SKILL.md", "LICENSE", "scripts/update_skill.py", "scripts/audit_release.py"}
ALLOWED_ROOT_FILES = {"SKILL.md", "LICENSE", "README.md"}
ALLOWED_DIRS = {"agents", "assets", "references", "scripts"}
VERSION_PATTERN = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"


class UpdateError(ValueError):
    pass


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(VERSION_PATTERN, value):
        raise UpdateError("Expected a stable major.minor.patch version.")
    return tuple(int(part) for part in value.split("."))


def skill_version(root):
    text = (root / "SKILL.md").read_text(encoding="utf-8")
    if not re.search(r"^name: " + re.escape(SKILL_NAME) + r"\s*$", text, re.MULTILINE):
        raise UpdateError("The target has a different Skill name.")
    match = re.search(r'^  version: [\"\']?(' + VERSION_PATTERN + r')[\"\']?\s*$', text, re.MULTILINE)
    if not match:
        raise UpdateError("SKILL.md has no supported version.")
    version_tuple(match.group(1))
    return match.group(1)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def json_object(data):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise UpdateError("Duplicate JSON key: " + key)
            result[key] = value
        return result
    value = json.loads(data, object_pairs_hook=unique_pairs)
    if not isinstance(value, dict):
        raise UpdateError("Expected a JSON object.")
    return value


def safe_relative(value):
    if not isinstance(value, str) or not value or "\\" in value or ":" in value or "\x00" in value:
        raise UpdateError("Invalid package path.")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in value.split("/")):
        raise UpdateError("Unsafe package path: " + value)
    if not (value in ALLOWED_ROOT_FILES or (len(path.parts) > 1 and path.parts[0] in ALLOWED_DIRS)):
        raise UpdateError("Unexpected package path: " + value)
    return value


def validate_record(record, expected_version=None):
    if record.get("schema") != 1 or record.get("skill") != SKILL_NAME:
        raise UpdateError("Unsupported install manifest.")
    version_tuple(record.get("version"))
    if expected_version is not None and record["version"] != expected_version:
        raise UpdateError("Manifest version does not match the release.")
    files = record.get("files")
    if not isinstance(files, dict) or not REQUIRED_FILES <= set(files) or len(files) > MAX_FILES:
        raise UpdateError("Incomplete or excessive package file list.")
    for name, digest in files.items():
        safe_relative(name)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise UpdateError("Invalid file digest: " + name)
    return record


def inventory(root):
    result = {}
    total = 0
    for directory, names, filenames in os.walk(root, followlinks=False):
        parent = Path(directory)
        for name in names:
            if (parent / name).is_symlink():
                raise UpdateError("Local directory contains a symlink.")
        names[:] = [name for name in names if name != "__pycache__"]
        for name in filenames:
            path = parent / name
            relative = path.relative_to(root).as_posix()
            if relative == INSTALL_RECORD or name == ".DS_Store" or name.endswith(".pyc"):
                continue
            if path.is_symlink() or not path.is_file():
                raise UpdateError("Local directory contains a nonregular file.")
            total += path.stat().st_size
            if len(result) >= MAX_FILES or total > MAX_EXPANDED:
                raise UpdateError("Local directory exceeds the supported Skill size; preserve and review local files.")
            result[relative] = sha256(path.read_bytes())
    return result


def local_snapshot(root, allow_changes=False):
    if not root.exists():
        return None
    if not root.is_dir() or (root / ".git").exists():
        raise UpdateError("Apply updates to an installed Skill directory, outside a Git checkout.")
    skill_version(root)
    files = inventory(root)
    try:
        record = validate_record(json_object((root / INSTALL_RECORD).read_bytes()), skill_version(root))
    except (OSError, ValueError) as error:
        if not allow_changes:
            raise UpdateError("No valid install record. Use --replace-local only after reviewing local files.") from error
    else:
        if files != record["files"] and not allow_changes:
            raise UpdateError("Local files were modified. Updates will preserve them; review before --replace-local.")
    return files


class GitHubRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        from urllib.parse import urlsplit
        location = urlsplit(newurl)
        if location.scheme != "https" or location.hostname not in {
            "github.com", "api.github.com", "objects.githubusercontent.com",
            "release-assets.githubusercontent.com",
        }:
            raise UpdateError("Unexpected release download redirect.")
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def download(url, limit):
    request = Request(url, headers={
        "User-Agent": SKILL_NAME + "-updater",
        "Accept": "application/vnd.github+json" if url == API_URL else "application/octet-stream",
    })
    with build_opener(GitHubRedirects()).open(request, timeout=8) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise UpdateError("Release download exceeds the size limit.")
    return data


def latest_release(fetch=download):
    release = json_object(fetch(API_URL, 1024 * 1024))
    tag = release.get("tag_name", "")
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise UpdateError("Unexpected release tag.")
    version = tag[1:]
    version_tuple(version)
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise UpdateError("Only published stable releases are supported.")
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("Missing release assets.")
    wanted = {"release-manifest.json", SKILL_NAME + "-v" + version + ".zip"}
    selected = {}
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("name") not in wanted:
            continue
        name = asset["name"]
        expected = "https://github.com/" + REPOSITORY + "/releases/download/" + tag + "/" + name
        if name in selected or asset.get("browser_download_url") != expected:
            raise UpdateError("Unexpected or duplicate release asset.")
        selected[name] = asset
    if set(selected) != wanted:
        raise UpdateError("The stable release has no complete install package.")
    return version, selected


def verify_asset(data, asset):
    digest = asset.get("digest")
    if digest is not None and digest != "sha256:" + sha256(data):
        raise UpdateError("GitHub asset digest does not match the download.")


def fetch_package(version, assets, fetch=download):
    manifest_asset = assets["release-manifest.json"]
    raw = fetch(manifest_asset["browser_download_url"], 256 * 1024)
    verify_asset(raw, manifest_asset)
    manifest = validate_record(json_object(raw), version)
    archive_name = SKILL_NAME + "-v" + version + ".zip"
    if manifest.get("archive") != archive_name:
        raise UpdateError("Unexpected archive name in manifest.")
    data = fetch(assets[archive_name]["browser_download_url"], MAX_ARCHIVE)
    verify_asset(data, assets[archive_name])
    if manifest.get("sha256") != sha256(data):
        raise UpdateError("Archive checksum mismatch.")
    return manifest, data


def unpack_package(manifest, data, destination):
    expected = set(manifest["files"]) | {INSTALL_RECORD}
    found = set()
    expanded = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(archive.infolist()) != len(expected):
            raise UpdateError("Archive has missing or extra entries.")
        for entry in archive.infolist():
            prefix = SKILL_NAME + "/"
            if not entry.filename.startswith(prefix):
                raise UpdateError("Unexpected archive root.")
            relative = entry.filename[len(prefix):]
            if relative != INSTALL_RECORD:
                safe_relative(relative)
            mode = entry.external_attr >> 16
            if entry.is_dir() or (stat.S_IFMT(mode) not in {0, stat.S_IFREG}):
                raise UpdateError("Only regular files are allowed in a release.")
            if relative not in expected or relative in found or entry.flag_bits & 1:
                raise UpdateError("Unexpected, duplicate, or encrypted archive entry.")
            expanded += entry.file_size
            if expanded > MAX_EXPANDED:
                raise UpdateError("Expanded release exceeds the size limit.")
            contents = archive.read(entry)
            if relative != INSTALL_RECORD and sha256(contents) != manifest["files"][relative]:
                raise UpdateError("Package file checksum mismatch: " + relative)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)
            target.chmod(0o755 if relative in {"scripts/audit_release.py", "scripts/update_skill.py"} else 0o644)
            found.add(relative)
    if found != expected:
        raise UpdateError("Package file inventory mismatch.")
    record = validate_record(json_object((destination / INSTALL_RECORD).read_bytes()), manifest["version"])
    if record["files"] != manifest["files"] or skill_version(destination) != manifest["version"]:
        raise UpdateError("Embedded install record does not match the release.")
    for name in manifest["files"]:
        if name.endswith(".py"):
            ast.parse((destination / name).read_bytes(), filename=name)


def write_json(path, value):
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


class UpdateLock:
    def __init__(self, state_dir):
        self.path = state_dir / "lock"

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.path.mkdir()
        except FileExistsError as error:
            # Never steal a live updater's lock. A stale lock may be removed manually.
            raise UpdateError("Another update is running, or a stale update lock needs review: " + str(self.path)) from error
        write_json(self.path / "owner.json", {"pid": os.getpid(), "started": time.time()})
        return self

    def __exit__(self, *_):
        shutil.rmtree(self.path)


def install(root, staged, snapshot, state_dir):
    if (inventory(root) if root.exists() else None) != snapshot:
        raise UpdateError("Local files changed during the download; update cancelled.")
    backup = state_dir / ("backup-" + uuid.uuid4().hex)
    had_target = root.exists()
    if had_target:
        os.replace(root, backup)
    try:
        os.replace(staged, root)
    except BaseException:
        if had_target:
            os.replace(backup, root)
        raise
    return str(backup) if had_target else None


def run_update(root, state_dir, *, auto=False, check_only=False, replace_local=False,
               fetch=download, now=None):
    now = time.time() if now is None else now
    if auto and os.environ.get("UNITY_IOS_REVIEW_AUTO_UPDATE", "1") == "0":
        return {"status": "disabled"}
    if auto and (root / ".git").exists():
        return {"status": "development_checkout"}
    state = {}
    try:
        state = json_object((state_dir / "state.json").read_bytes())
    except (OSError, ValueError):
        pass
    last = state.get("last_auto_check", 0)
    if auto and isinstance(last, (int, float)) and 0 <= now - last < CHECK_INTERVAL:
        return {"status": "cached", "checked_at": last, "latest": state.get("latest")}
    root.parent.mkdir(parents=True, exist_ok=True)
    with UpdateLock(state_dir):
        current = skill_version(root) if root.exists() else None
        snapshot = None
        if not check_only:
            snapshot = local_snapshot(root, replace_local)
        if auto:
            write_json(state_dir / "state.json", {"last_auto_check": now, "latest": state.get("latest")})
        latest, assets = latest_release(fetch)
        result = {"status": "current", "current": current, "latest": latest, "repository": REPOSITORY}
        if current is None or version_tuple(latest) > version_tuple(current):
            result["status"] = "available"
            if not check_only:
                manifest, archive = fetch_package(latest, assets, fetch)
                with tempfile.TemporaryDirectory(prefix="." + SKILL_NAME + "-", dir=root.parent) as temporary:
                    staged = Path(temporary) / SKILL_NAME
                    staged.mkdir()
                    unpack_package(manifest, archive, staged)
                    result["backup"] = install(root, staged, snapshot, state_dir)
                result["status"] = "updated"
        if auto:
            write_json(state_dir / "state.json", {"last_auto_check": now, "latest": latest})
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=Path(__file__).resolve().parents[1])
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--auto", action="store_true", help="Check/apply at most once per 24 hours.")
    modes.add_argument("--check", action="store_true", help="Check the stable release without installing.")
    parser.add_argument("--replace-local", action="store_true", help="Explicitly allow replacing edited files, retaining a backup.")
    parser.add_argument("--state-dir", type=Path, help="Override the update cache/backup directory.")
    args = parser.parse_args()
    root = args.target.expanduser().resolve()
    state_dir = args.state_dir.expanduser().resolve() if args.state_dir else root.parent / ("." + root.name + "-updates")
    try:
        if root == state_dir or root in state_dir.parents or state_dir in root.parents:
            raise UpdateError("The install and update-state directories must be separate siblings.")
        result = run_update(root, state_dir, auto=args.auto, check_only=args.check, replace_local=args.replace_local)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, SyntaxError) as error:
        result = {"status": "error", "message": str(error), "retained_current": root.exists()}
        print(json.dumps(result, ensure_ascii=False))
        return 0 if args.auto else 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
