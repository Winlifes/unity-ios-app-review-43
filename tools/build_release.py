#!/usr/bin/env python3
"""Build the install zip and checksum manifest from the repository's runtime files."""

import argparse
import json
import stat
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from update_skill import (  # noqa: E402
    ALLOWED_DIRS, ALLOWED_ROOT_FILES, INSTALL_RECORD, SKILL_NAME,
    sha256, skill_version, validate_record,
)


def build_release(root, output):
    version = skill_version(root)
    files = {}
    for relative in sorted(ALLOWED_ROOT_FILES):
        path = root / relative
        if path.is_file():
            files[relative] = path.read_bytes()
    for directory in sorted(ALLOWED_DIRS):
        for path in sorted((root / directory).rglob("*")):
            if path.is_symlink():
                raise ValueError("Release files cannot be symlinks.")
            if path.is_file() and "__pycache__" not in path.parts and not path.name.endswith(".pyc"):
                files[path.relative_to(root).as_posix()] = path.read_bytes()
    record = validate_record({
        "schema": 1, "skill": SKILL_NAME, "version": version,
        "files": {name: sha256(data) for name, data in sorted(files.items())},
    })
    files[INSTALL_RECORD] = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")
    output.mkdir(parents=True, exist_ok=True)
    archive_path = output / (SKILL_NAME + "-v" + version + ".zip")
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(SKILL_NAME + "/" + name, date_time=(2020, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            executable = name in {"scripts/audit_release.py", "scripts/update_skill.py"}
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
            archive.writestr(entry, data)
    manifest = dict(record, archive=archive_path.name, sha256=sha256(archive_path.read_bytes()))
    manifest_path = output / "release-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return archive_path, manifest_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--tag", help="Require an exact version tag for publication.")
    args = parser.parse_args()
    if args.tag is not None and args.tag != "v" + skill_version(ROOT):
        parser.error("The release tag does not match SKILL.md metadata.version.")
    archive, manifest = build_release(ROOT, args.output)
    print(json.dumps({"archive": str(archive), "manifest": str(manifest)}))
