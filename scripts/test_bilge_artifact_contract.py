# Dosya Yolu: REPO_ROOT/scripts/test_bilge_artifact_contract.py
# Amac: Model manifesti ve dosya butunlugu kararlarini dogrulamak
# Modul - Python
# Version: 0.1.0
# Aciklama: Sentetik, salt okunur test fixture; kurulum veya aktivasyon yok
# Bagimli Oldugu Katman: Test
"""Offline synthetic artifact checks, not a production security boundary."""
import hashlib
import re
import stat
import tempfile
import unittest
from pathlib import Path

MAX_FILES = 64
MAX_FILE_BYTES = 1024 * 1024  # Synthetic fixtures only, not model weights.
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
SEGMENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}\Z")
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10))}


def parts_for(value):
    if type(value) is not str or len(value) > 512:
        raise ValueError("invalid path")
    parts = value.split("/")
    for part in parts:
        if (not SEGMENT.fullmatch(part) or part.endswith(".")
                or part.split(".")[0].upper() in RESERVED):
            raise ValueError("invalid path component")
    return parts


def validate_manifest(manifest):
    if type(manifest) is not dict or set(manifest) != {"revision", "files"}:
        raise ValueError("manifest schema")
    if type(manifest["revision"]) is not str or not HEX64.fullmatch(manifest["revision"]):
        raise ValueError("synthetic revision digest")
    entries = manifest["files"]
    if type(entries) is not list or not 1 <= len(entries) <= MAX_FILES:
        raise ValueError("file count")
    seen = set()
    for entry in entries:
        if type(entry) is not dict or set(entry) != {"path", "size", "sha256"}:
            raise ValueError("entry schema")
        key = tuple(p.lower() for p in parts_for(entry["path"]))
        if any(key[:len(old)] == old or old[:len(key)] == key for old in seen):
            raise ValueError("duplicate or conflicting path")
        seen.add(key)
        if type(entry["size"]) is not int or not 1 <= entry["size"] <= MAX_FILE_BYTES:
            raise ValueError("synthetic size")
        if type(entry["sha256"]) is not str or not HEX64.fullmatch(entry["sha256"]):
            raise ValueError("invalid digest")
    return entries


def ordinary(path, expected_kind):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("link or reparse point")
    if not expected_kind(info.st_mode):
        raise ValueError("unexpected file type")
    return info


def inspect(root, manifest):
    entries = validate_manifest(manifest)
    ordinary(root, stat.S_ISDIR)
    for entry in entries:
        path = root
        parts = parts_for(entry["path"])
        for part in parts[:-1]:
            path = path / part
            ordinary(path, stat.S_ISDIR)
        path = path / parts[-1]
        info = ordinary(path, stat.S_ISREG)
        if info.st_size != entry["size"]:
            raise ValueError("size mismatch")
        with path.open("rb") as stream:
            data = stream.read(entry["size"] + 1)
        if len(data) != entry["size"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError("digest mismatch")
    return {"integrity": "MATCH", "provenance": "NOT_VERIFIED", "enabled": False}


class ArtifactContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "model"
        self.root.mkdir()
        self.data = b"synthetic"
        self.file = self.root / "weights.bin"
        self.file.write_bytes(self.data)
        self.entry = {"path": "weights.bin", "size": len(self.data),
                      "sha256": hashlib.sha256(self.data).hexdigest()}
        self.manifest = {"revision": "a" * 64, "files": [self.entry]}

    def test_valid_never_activates(self):
        self.assertEqual(inspect(self.root, self.manifest),
                         {"integrity": "MATCH", "provenance": "NOT_VERIFIED", "enabled": False})

    def test_same_size_corruption(self):
        self.file.write_bytes(b"x" * len(self.data))
        with self.assertRaises(ValueError):
            inspect(self.root, self.manifest)

    def test_size_and_missing(self):
        self.file.write_bytes(b"x")
        with self.assertRaises(ValueError):
            inspect(self.root, self.manifest)
        self.file.unlink()
        with self.assertRaises(FileNotFoundError):
            inspect(self.root, self.manifest)

    def test_invalid_paths(self):
        for name in ("../weights.bin", "/weights.bin", "C:weights.bin", "a\\b", "a//b",
                     "a/./b", "a/../b", "//server/share", "file:stream", "CON.txt", "x."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_manifest(dict(self.manifest, files=[dict(self.entry, path=name)]))

    def test_duplicates_and_prefix(self):
        for name in ("WEIGHTS.BIN", "weights.bin/child"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_manifest(dict(self.manifest, files=[self.entry, dict(self.entry, path=name)]))

    def test_schema_and_bounds(self):
        for changes in ({"size": True}, {"size": 0}, {"size": MAX_FILE_BYTES + 1},
                        {"sha256": "x" * 64}, {"enabled": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_manifest(dict(self.manifest, files=[dict(self.entry, **changes)]))
        with self.assertRaises(ValueError):
            validate_manifest(dict(self.manifest, revision="latest"))

    def test_nested_regular_file(self):
        (self.root / "sub").mkdir()
        self.file.rename(self.root / "sub" / "weights.bin")
        self.entry["path"] = "sub/weights.bin"
        self.assertEqual(inspect(self.root, self.manifest)["integrity"], "MATCH")

    def test_links_rejected(self):
        outside = self.root.parent / "outside.bin"
        outside.write_bytes(self.data)
        self.file.unlink()
        try:
            self.file.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"symlink unavailable: {exc.__class__.__name__}")
        with self.assertRaises(ValueError):
            inspect(self.root, self.manifest)
        self.file.unlink()
        (self.root / "sub").symlink_to(self.root.parent, target_is_directory=True)
        self.entry["path"] = "sub/outside.bin"
        with self.assertRaises(ValueError):
            inspect(self.root, self.manifest)


if __name__ == "__main__":
    unittest.main()
