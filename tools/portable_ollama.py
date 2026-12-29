# Dosya Yolu: REPO_ROOT/tools/portable_ollama.py
# Amac: Sabit resmi Windows Ollama portable motorunun guvenli kurulumu
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Motor paketi; model indirme veya native worker yetkisi yok
# Bagimli Oldugu Katman: Tool | Runtime

"""Trusted host-only acquisition of an exact portable Ollama runtime."""

from dataclasses import dataclass
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request
import zipfile

from tools.runtime_instance_lock import hold_runtime_instance, RuntimeInstanceBusyError


@dataclass(frozen=True)
class Asset:
    version: str
    size: int
    sha256: str
    payload_sha256: str | None = None


# @dev-id NOVA10-OLLAMA-PORTABLE-001
# @contract Exact official release and publisher SHA; no mutable latest URL.
OFFICIAL = Asset("0.40.26", 1812044673,
                 "29af00634c3e9122d0c48bc4973b96b5a1fd62ce359b0a25043c36c522bfc891",
                 "cbeded1d3f272f3052acc2342cac107631665ec7c4f0f06a5d6cd25ff79c22c2")
URL = "https://github.com/ollama/ollama/releases/download/v0.40.26/ollama-windows-amd64.zip"
ASSET_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
MANIFEST = ".nova10-ollama-install.json"
STAGING_MARKER = ".nova10-owned-preparation.json"
MAX_FILES = 4096
MAX_EXPANDED = 8 * 1024**3
CHUNK = 1024 * 1024
RESERVED = re.compile(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)")
PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. +()@-]{0,127}")


class PortableOllamaError(RuntimeError):
    pass


def _require(condition, code):
    if not condition:
        raise PortableOllamaError(code)


def _check_cancel(cancel):
    if cancel.is_set():
        raise PortableOllamaError("OLLAMA_PREPARE_CANCELLED")


def _plain(path):
    """Reject symbolic links and Windows junctions/reparse points."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    _require(not stat.S_ISLNK(info.st_mode)
             and not getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400),
             "OLLAMA_PATH_REDIRECTED")


def _mkdir(path):
    _plain(path)
    path.mkdir(exist_ok=True)
    _plain(path)
    _require(path.is_dir(), "OLLAMA_PATH_INVALID")


def _digest(path, cancel):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            _check_cancel(cancel)
            h.update(chunk)
    return h.hexdigest()


def _payload_digest(files):
    raw = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hashlib.sha256(raw).hexdigest()


def _asset_url(value):
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and url.hostname in ASSET_HOSTS
                and url.port in (None, 443) and not url.username and not url.password
                and not url.fragment)
    except ValueError:
        return False


class _AssetRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _require(_asset_url(newurl), "OLLAMA_DOWNLOAD_REDIRECT_DENIED")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_official(path, asset, progress, cancel):
    """No browser URL, token, proxy, mutable version or external data."""
    _require(asset == OFFICIAL, "OLLAMA_RELEASE_UNAPPROVED")
    opener = build_opener(ProxyHandler({}), _AssetRedirect())
    deadline = time.monotonic() + 3600
    size = 0
    try:
        with opener.open(Request(URL, headers={"User-Agent": "Nova10-Portable-Ollama/1"}), timeout=20) as response:
            _require(response.status == 200 and _asset_url(response.geturl()), "OLLAMA_DOWNLOAD_UNAVAILABLE")
            declared = response.headers.get("Content-Length")
            _require(declared is None or (declared.isdecimal() and int(declared) == asset.size),
                     "OLLAMA_ARCHIVE_SIZE")
            with path.open("xb") as out:
                while True:
                    _check_cancel(cancel)
                    _require(time.monotonic() < deadline, "OLLAMA_DOWNLOAD_TIMEOUT")
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    size += len(chunk)
                    _require(size <= asset.size, "OLLAMA_ARCHIVE_SIZE")
                    out.write(chunk)
                    progress("downloading", size, asset.size)
                out.flush()
                os.fsync(out.fileno())
        _require(size == asset.size, "OLLAMA_ARCHIVE_SIZE")
    except PortableOllamaError:
        raise
    except (OSError, ValueError, RuntimeError, http.client.HTTPException):
        raise PortableOllamaError("OLLAMA_DOWNLOAD_UNAVAILABLE") from None


def _safe_parts(name):
    clean = name.removesuffix("/")
    parts = clean.split("/")
    _require(bool(clean) and len(clean) <= 240 and "\\" not in name
             and all(PART.fullmatch(p) and not p.endswith((".", " ")) and not RESERVED.match(p)
                     for p in parts)
             and parts[0].casefold() != MANIFEST.casefold(),
             "OLLAMA_ARCHIVE_PATH_INVALID")
    return parts


def _archive_entries(z):
    """Validate all directory/file names and limits before writing any output."""
    infos = z.infolist()
    _require(0 < len(infos) <= MAX_FILES, "OLLAMA_ARCHIVE_LIMIT")
    kinds, spellings, explicit = {}, {}, set()
    files = []
    total = 0
    for info in infos:
        parts = _safe_parts(info.filename)
        mode = stat.S_IFMT(info.external_attr >> 16)
        _require(mode in (0, stat.S_IFREG, stat.S_IFDIR) and not info.flag_bits & 1,
                 "OLLAMA_ARCHIVE_ENTRY_INVALID")
        is_dir = info.is_dir()
        _require((mode != stat.S_IFDIR or is_dir) and (mode != stat.S_IFREG or not is_dir),
                 "OLLAMA_ARCHIVE_ENTRY_INVALID")
        for i in range(len(parts)):
            text = "/".join(parts[:i+1])
            folded = text.casefold()
            kind = "dir" if i < len(parts)-1 or is_dir else "file"
            _require(folded not in spellings or spellings[folded] == text,
                     "OLLAMA_ARCHIVE_COLLISION")
            _require(folded not in kinds or kinds[folded] == kind,
                     "OLLAMA_ARCHIVE_COLLISION")
            spellings[folded], kinds[folded] = text, kind
        key = "/".join(parts).casefold()
        _require(key not in explicit, "OLLAMA_ARCHIVE_COLLISION")
        explicit.add(key)
        if not is_dir:
            total += info.file_size
            _require(total <= MAX_EXPANDED, "OLLAMA_ARCHIVE_LIMIT")
            files.append((info, parts))
    _require("ollama.exe" in kinds and kinds["ollama.exe"] == "file"
             and spellings["ollama.exe"] == "ollama.exe", "OLLAMA_ARCHIVE_ENTRYPOINT")
    return files, total


class PortableOllamaInstaller:
    """Versioned engine folder; never replace an existing unknown installation.

    The optional asset/fetch inputs are in-process test seams, not UI or
    environment configuration. Production always uses the immutable vendor.
    """

    def __init__(self, app_root, *, asset=OFFICIAL, fetch=fetch_official,
                 minimum_free=4 * 1024**3):
        self.app_root = Path(app_root).absolute()
        self.base = self.app_root / "runtime" / "ollama"
        self.install_dir = self.base / ("runtime-v" + asset.version)
        self.asset, self._fetch, self._minimum_free = asset, fetch, minimum_free

    def _base(self):
        _plain(self.app_root)
        _require(self.app_root.is_dir() and self.app_root.resolve() == self.app_root,
                 "OLLAMA_PATH_INVALID")
        # Existing P0.17 data must not trigger a duplicate 1.8 GB download.
        # Never move/delete user data automatically; the stopped app can be
        # upgraded by copying the old folder to runtime/ollama.
        legacy = self.app_root / "ollama"
        _plain(legacy)
        _mkdir(self.base.parent)
        _plain(self.base)
        _require(not legacy.exists() or self.install_dir.is_dir(), "OLLAMA_LEGACY_LAYOUT")
        _mkdir(self.base)
        _require(self.base.resolve() == self.base, "OLLAMA_PATH_REDIRECTED")

    def _existing(self, cancel):
        _plain(self.install_dir)
        _require(self.install_dir.is_dir(), "OLLAMA_EXISTING_INVALID")
        marker = self.install_dir / MANIFEST
        _plain(marker)
        try:
            _require(marker.is_file() and marker.stat().st_size <= 2_000_000, "OLLAMA_EXISTING_INVALID")
            data = json.loads(marker.read_text("utf-8"))
            _require(data["version"] == self.asset.version and data["archive_sha256"] == self.asset.sha256
                     and type(data["files"]) is dict and 0 < len(data["files"]) <= MAX_FILES
                     and "ollama.exe" in data["files"], "OLLAMA_EXISTING_INVALID")
            if self.asset.payload_sha256 is not None:
                _require(_payload_digest(data["files"]) == self.asset.payload_sha256, "OLLAMA_EXISTING_INVALID")
            got = {}
            count = 0
            total = 0
            for root, dirs, files in os.walk(self.install_dir, followlinks=False):
                root = Path(root)
                for name in dirs + files:
                    path = root / name
                    _plain(path)
                    count += 1
                    _require(count <= MAX_FILES, "OLLAMA_EXISTING_INVALID")
                for name in files:
                    path = root / name
                    if path == marker:
                        continue
                    total += path.stat().st_size
                    _require(path.is_file() and total <= MAX_EXPANDED, "OLLAMA_EXISTING_INVALID")
                    got[path.relative_to(self.install_dir).as_posix()] = _digest(path, cancel)
            _require(got == data["files"], "OLLAMA_EXISTING_INVALID")
        except (OSError, KeyError, ValueError, TypeError):
            raise PortableOllamaError("OLLAMA_EXISTING_INVALID") from None
        return self.install_dir / "ollama.exe"

    def _discard_owned_staging(self):
        # The OS install lock is held. Only marked private preparation dirs
        # from previous interrupted attempts with the exact vendor identity
        # may be discarded. Never traverse unknown or redirected paths.
        for candidate in self.base.glob(".prepare-*"):
            try:
                _plain(candidate)
                marker = candidate / STAGING_MARKER
                _plain(marker)
                if (not candidate.is_dir() or not marker.is_file()
                        or marker.stat().st_size > 1024):
                    continue
                expected = {"archive_sha256": self.asset.sha256, "stage": candidate.name}
                if json.loads(marker.read_text("utf-8")) != expected:
                    continue
                for root, dirs, files in os.walk(candidate, followlinks=False):
                    for name in dirs + files:
                        _plain(Path(root) / name)
                shutil.rmtree(candidate)
            except (OSError, ValueError, PortableOllamaError):
                # Preserve an unverified or redirected directory; user can
                # inspect it. Do not try deletion via another route.
                continue

    def prepare(self, progress, cancel):
        _check_cancel(cancel)
        self._base()
        lock = self.base / "runtime.lock"
        _plain(lock)
        try:
            with hold_runtime_instance(self.base):
                _check_cancel(cancel)
                progress("checking", 0, 0)
                self._discard_owned_staging()
                if self.install_dir.exists() or self.install_dir.is_symlink():
                    exe = self._existing(cancel)
                    progress("ready", 0, 0)
                    return exe
                _require(shutil.disk_usage(self.base).free >= self.asset.size + self._minimum_free,
                         "OLLAMA_DISK_SPACE")
                with tempfile.TemporaryDirectory(prefix=".prepare-", dir=self.base) as temp:
                    temp = Path(temp)
                    (temp / STAGING_MARKER).write_text(json.dumps({"archive_sha256":self.asset.sha256, "stage":temp.name}), "utf-8")
                    archive = temp / "asset.zip"
                    self._fetch(archive, self.asset, progress, cancel)
                    _check_cancel(cancel)
                    progress("verifying", 0, self.asset.size)
                    _plain(archive)
                    _require(archive.is_file() and archive.stat().st_size == self.asset.size,
                             "OLLAMA_ARCHIVE_SIZE")
                    _require(_digest(archive, cancel) == self.asset.sha256, "OLLAMA_ARCHIVE_HASH")
                    stage = temp / "payload"
                    stage.mkdir()
                    payload = {}
                    done = 0
                    try:
                        with zipfile.ZipFile(archive) as z:
                            files, total = _archive_entries(z)
                            _require(shutil.disk_usage(self.base).free >= total,
                                     "OLLAMA_DISK_SPACE")
                            for info, parts in files:
                                _check_cancel(cancel)
                                target = stage.joinpath(*parts)
                                target.parent.mkdir(parents=True, exist_ok=True)
                                h = hashlib.sha256()
                                size = 0
                                with z.open(info) as source, target.open("xb") as out:
                                    while chunk := source.read(CHUNK):
                                        _check_cancel(cancel)
                                        size += len(chunk)
                                        _require(size <= info.file_size, "OLLAMA_ARCHIVE_LIMIT")
                                        h.update(chunk)
                                        out.write(chunk)
                                        done += len(chunk)
                                        progress("extracting", done, total)
                                _require(size == info.file_size, "OLLAMA_ARCHIVE_SIZE")
                                payload["/".join(parts)] = h.hexdigest()
                    except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
                        if isinstance(exc, PortableOllamaError):
                            raise
                        raise PortableOllamaError("OLLAMA_ARCHIVE_INVALID") from None
                    _require(self.asset.payload_sha256 is None or
                             _payload_digest(payload) == self.asset.payload_sha256, "OLLAMA_PAYLOAD_HASH")
                    (stage / MANIFEST).write_text(json.dumps({"version": self.asset.version,
                        "archive_sha256": self.asset.sha256, "files": payload}, sort_keys=True), "utf-8")
                    _check_cancel(cancel)
                    _require(not self.install_dir.exists() and not self.install_dir.is_symlink(),
                             "OLLAMA_EXISTING_INVALID")
                    stage.rename(self.install_dir)
                progress("ready", 0, 0)
                return self.install_dir / "ollama.exe"
        except RuntimeInstanceBusyError:
            raise PortableOllamaError("OLLAMA_PREPARE_BUSY") from None
        except OSError:
            raise PortableOllamaError("OLLAMA_PREPARE_IO") from None
