"""Shared file handling and result records for the release audit."""

import hashlib
import json
import os
from pathlib import Path


def check(identifier, status, subject, message, fix="", source="", details=None):
    return {
        "id": identifier,
        "status": status,
        "subject": str(subject),
        "message": message,
        "fix": fix,
        "source": source,
        "details": {} if details is None else details,
    }


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON contains a repeated key: " + key)
        result[key] = value
    return result


def load_json(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(stream, object_pairs_hook=unique_keys)


def resolve_path(value, base):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A file or directory path must be a nonempty string.")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def file_digests(path, algorithms=("sha256",)):
    digests = {algorithm: hashlib.new(algorithm) for algorithm in algorithms}
    before = path.stat()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            for digest in digests.values():
                digest.update(block)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise OSError("File changed while being read: " + str(path))
    return {algorithm: digest.hexdigest() for algorithm, digest in digests.items()}


def file_hash(path, algorithm="sha256"):
    return file_digests(path, (algorithm,))[algorithm]


def read_bytes(path, inputs):
    data = path.read_bytes()
    inputs[str(path)] = hashlib.sha256(data).hexdigest()
    return data


def read_text(path, inputs):
    data = read_bytes(path, inputs)
    encoding = "utf-8-sig"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    return data.decode(encoding)


def walk_files(root, excluded=()):
    excluded = set(excluded)

    def raise_error(error):
        raise error

    for directory, folders, filenames in os.walk(root, onerror=raise_error):
        folders[:] = sorted(name for name in folders if name not in excluded)
        for name in sorted(filenames):
            yield Path(directory) / name
