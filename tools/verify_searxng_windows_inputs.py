# Dosya Yolu: REPO_ROOT/tools/verify_searxng_windows_inputs.py
# Amac: Sabit Windows SearXNG portable QA girdileri ve kaynak/notices butunlugu.
# Modul - Python QA | BURAK DEV STANDARD
"""Stage isolated developer inputs only; never launch, install or grant authority.

The upstream runtime and corresponding source stay separate (AGPL). No
product package, public service, arbitrary endpoint or network execution.
"""
from __future__ import annotations
import argparse
import base64
import csv
from email.parser import BytesParser
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

from tools import windows_qa_package as qa
from tools.build_pdf_runtime import CPYTHON_SHA, CPYTHON_SIZE, CPYTHON_LICENSE_SHA

ROOT = Path(__file__).resolve().parent / "searxng-qa"
SOURCE = "66aa12c6f5fa1a76d4be1918c6c1cd296f18a749"
TREE = "dd5eea632f112f250b2e82284df7390cc594a857"
INPUT_SHA = "2d46d71b24b393472132ae4019f7fb905c7540432ccf4c8bb7372c491e50faeb"
LOCK_SHA = "a398a9cbda33851e0ccbeb0a7671818c3ca44c7bd70323d98754cd2b5ffecab1"
PATCH_SHA = "8ec0daad36743387778a2a3fa384280b0a2d785a9a6393b55182a6321394a3a9"
FROZEN_SHA = "fcc6b5c6e4edcbbb04a8a46f1b59f14f0d757c38a5c4693934c89217103b50c7"
VALKEY_BEFORE = "b65fa33c20452ab5add75796d63f500e7e4dfc3eb80f9305ba31665410d5592e"
VALKEY_AFTER = "41acff637a4963790506e45c167531d4410d50540079b3e44ea47a2bf85a61c0"
LICENSE_SHA = "57c8ff33c9c0cfc3ef00e650a1cc910d7ee479a8bc509f6c9209a7c2a11399d6"
PTH = b"python314.zip\n.\nsite\nupstream\n"
MAX_FILES = 10000
MAX_BYTES = 256 * 1024**2


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n"


def pinned(path, digest, size=None):
    need(path.is_file() and qa.plain(path) and (size is None or path.stat().st_size == size)
         and qa.digest(path) == digest, "SEARX_WIN_INPUT_PIN")


def inputs():
    p = ROOT / "windows-inputs.json"
    pinned(p, INPUT_SHA)
    pinned(ROOT / "requirements-windows-py314.lock", LOCK_SHA)
    pinned(ROOT / "windows-valkey-diagnostics.patch", PATCH_SHA)
    pinned(ROOT / "windows-version-frozen.py", FROZEN_SHA)
    info = json.loads(p.read_bytes())
    expected = {"schema": "nova10.searxng-windows-inputs.v1", "source_sha": SOURCE,
                "source_tree": TREE, "python": "3.14.11", "platform": "windows-amd64"}
    need(all(info.get(k) == v for k, v in expected.items()) and
         set(info) == set(expected) | {"wheels"}, "SEARX_WIN_INPUT_SCHEMA")
    rows = info["wheels"]
    need(len(rows) == 36 and len({x["filename"] for x in rows}) == 36
         and sum(x["bytes"] for x in rows) == 24543942, "SEARX_WIN_INPUT_COUNT")
    return rows


def validate_wheel(archive, row):
    pinned(archive, row["sha256"], row["bytes"])
    with zipfile.ZipFile(archive) as z:
        files = {i.filename for i in z.infolist() if not i.is_dir()}
        need(len(files) == sum(not i.is_dir() for i in z.infolist()) and
             all(not any(p.endswith((".pth", ".data")) for p in qa.clean_relative(n).parts)
                 for n in files), "SEARX_WIN_WHEEL_PATH")
        rec = [n for n in files if n.endswith(".dist-info/RECORD")]
        need(len(rec) == 1, "SEARX_WIN_WHEEL_RECORD")
        record = rec[0]
        dist = record.removesuffix("RECORD")
        meta = BytesParser().parsebytes(z.read(dist + "METADATA"))
        name = re.sub(r"[-_.]+", "-", meta["Name"]).lower()
        need(name == row["name"] and meta["Version"] == row["version"] and
             meta["License-Expression"] == row["license_expression"], "SEARX_WIN_WHEEL_METADATA")
        seen = set()
        for fields in csv.reader(io.StringIO(z.read(record).decode("utf-8"), newline="")):
            need(len(fields) == 3, "SEARX_WIN_WHEEL_RECORD")
            path, digest, size = fields
            need(path in files and path not in seen, "SEARX_WIN_WHEEL_RECORD")
            seen.add(path)
            if path == record:
                need(digest == size == "", "SEARX_WIN_WHEEL_RECORD_SELF")
                continue
            raw = z.read(path)
            encoded = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode("ascii")
            need(digest == "sha256=" + encoded and size == str(len(raw)), "SEARX_WIN_WHEEL_RECORD_HASH")
        need(seen == files, "SEARX_WIN_WHEEL_RECORD_CLOSURE")
        notices = row["license_file_paths"]
        need(bool(notices) and all(n.startswith(dist) and n in files and z.getinfo(n).file_size > 0
                                   for n in notices), "SEARX_WIN_WHEEL_NOTICE")
        return len(seen) - 1


def git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args], timeout=60)


def source_inputs(source, target, source_tar):
    need(source.is_dir() and qa.plain(source) and source.resolve() == source, "SEARX_WIN_SOURCE")
    need(git(source, "rev-parse", "HEAD").strip() == SOURCE.encode() and
         git(source, "rev-parse", "HEAD^{tree}").strip() == TREE.encode() and
         not git(source, "status", "--porcelain", "--untracked-files=all"), "SEARX_WIN_SOURCE_PIN")
    paths = ("searx", "LICENSE", "AUTHORS.rst", "requirements.txt", "setup.py")
    archive = target.parent / "upstream-source.zip"
    # Store-only avoids a compressor/version-dependent archive digest. Verify
    # every extracted Git blob (not a Windows CRLF-translated worktree).
    with archive.open("xb") as out:
        subprocess.run(["git", "-C", str(source), "archive", "--format=zip", "-0", SOURCE, *paths],
                       stdout=out, timeout=60, check=True)
    qa.extract_verified_zip(archive, target)
    expected = {}
    for entry in git(source, "ls-tree", "-rz", SOURCE, *paths).split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, digest = meta.split()
        need(mode in (b"100644", b"100755") and kind == b"blob", "SEARX_WIN_SOURCE_MODE")
        rel = qa.clean_relative(name.decode("utf-8")).as_posix()
        need(rel not in expected and rel.casefold() not in {p.casefold() for p in expected},
             "SEARX_WIN_SOURCE_PATH")
        expected[rel] = digest.decode("ascii")
    observed = qa.sha_inventory(target)
    need(len(expected) == 621 and set(expected) == set(observed), "SEARX_WIN_SOURCE_CLOSURE")
    for rel, digest in expected.items():
        raw = (target / rel).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        need(blob == digest, "SEARX_WIN_SOURCE_BLOB")
    archive.unlink()
    pinned(target / "LICENSE", LICENSE_SHA)
    # Full unmodified corresponding source archive, not imported/extracted by
    # the QA runtime. The patch is retained independently under the same AGPL.
    with source_tar.open("xb") as out:
        subprocess.run(["git", "-C", str(source), "archive", "--format=tar", SOURCE],
                       stdout=out, timeout=60, check=True)
    need(0 < source_tar.stat().st_size < 64 * 1024**2, "SEARX_WIN_SOURCE_ARCHIVE")
    return len(expected)


def patch_valkey(path):
    pinned(path, VALKEY_BEFORE)
    original = path.read_bytes()
    new = original.replace(b"import pwd\n", b'if os.name != "nt":\n    import pwd\n')
    new = new.replace(
        b'        _pw = pwd.getpwuid(os.getuid())\n        logger.exception("[%s (%s)] can\'t connect valkey DB ...", _pw.pw_name, _pw.pw_uid)\n',
        b'        if os.name == "nt":\n            logger.error("can\'t connect valkey DB ...")\n        else:\n            _pw = pwd.getpwuid(os.getuid())\n            logger.exception("[%s (%s)] can\'t connect valkey DB ...", _pw.pw_name, _pw.pw_uid)\n')
    need(sha(new) == VALKEY_AFTER, "SEARX_WIN_PATCH_RESULT")
    import difflib
    diff = b"".join(difflib.diff_bytes(difflib.unified_diff, original.splitlines(keepends=True),
                    new.splitlines(keepends=True), fromfile=b"a/searx/valkeydb.py", tofile=b"b/searx/valkeydb.py", n=0))
    need(diff == (ROOT / "windows-valkey-diagnostics.patch").read_bytes(), "SEARX_WIN_PATCH_PROVENANCE")
    path.write_bytes(new)


def inventory(root):
    need(root.is_dir() and qa.plain(root) and root.resolve() == root, "SEARX_WIN_ROOT")
    rows, folded, total = {}, set(), 0
    for path in sorted(root.rglob("*")):
        rel = qa.clean_relative(path.relative_to(root).as_posix()).as_posix()
        need(qa.plain(path) and rel.casefold() not in folded and
             len(folded) < MAX_FILES * 2, "SEARX_WIN_INVENTORY")
        folded.add(rel.casefold())
        if path.is_dir():
            continue
        need(path.is_file(), "SEARX_WIN_INVENTORY")
        size = path.stat().st_size
        if rel == "candidate-manifest.json":
            need(size <= 2 * 1024**2, "SEARX_WIN_MANIFEST_SIZE")
            continue
        total += size
        need(total <= MAX_BYTES and len(rows) < MAX_FILES, "SEARX_WIN_INVENTORY")
        rows[rel] = {"size":size, "sha256":qa.digest(path)}
    need(bool(rows), "SEARX_WIN_INVENTORY")
    return rows


def verify(root, manifest_sha):
    path = root / "candidate-manifest.json"
    need(isinstance(manifest_sha, str) and re.fullmatch(r"[a-f0-9]{64}", manifest_sha)
         and path.is_file() and qa.plain(path) and 0 < path.stat().st_size <= 2 * 1024**2,
         "SEARX_WIN_MANIFEST_SIZE")
    pinned(path, manifest_sha)
    raw = path.read_bytes()
    info = json.loads(raw)
    need(canonical(info) == raw and info["schema"] == "nova10.searxng-windows-stage.v1" and
         info["source_sha"] == SOURCE and info["source_tree"] == TREE and
         info["windows_runtime_test"] == "NOT_RUN" and info["qa_only"] is True and
         info["distribution_ready"] is False and info["product_authority"] is False and
         info["files"] == inventory(root), "SEARX_WIN_MANIFEST")
    need((root / "python314._pth").read_bytes() == PTH, "SEARX_WIN_PYTHON_PATH")
    pinned(root / "LICENSE.txt", CPYTHON_LICENSE_SHA)
    pinned(root / "upstream/LICENSE", LICENSE_SHA)
    pinned(root / "upstream/searx/valkeydb.py", VALKEY_AFTER)
    pinned(root / "upstream/searx/version_frozen.py", FROZEN_SHA)
    pinned(root / "corresponding-source/windows-version-frozen.py", FROZEN_SHA)
    pinned(root / "corresponding-source/windows-valkey-diagnostics.patch", PATCH_SHA)
    pinned(root / "corresponding-source/windows-inputs.json", INPUT_SHA)
    pinned(root / "corresponding-source/requirements-windows-py314.lock", LOCK_SHA)
    for row in inputs():
        for n in row["license_file_paths"]:
            notice = root / "site" / n
            need(notice.is_file() and qa.plain(notice) and notice.stat().st_size > 0,
                 "SEARX_WIN_NOTICE")
    return info


def stage(upstream, cpython, wheels, output):
    pinned(cpython, CPYTHON_SHA, CPYTHON_SIZE)
    need(wheels.is_dir() and qa.plain(wheels) and wheels.resolve() == wheels, "SEARX_WIN_WHEEL_ROOT")
    rows = inputs()
    need({p.name for p in wheels.iterdir()} == {r["filename"] for r in rows}, "SEARX_WIN_WHEEL_SET")
    need(output.is_absolute() and output.parent.resolve() == output.parent and
         output.parent.is_dir() and qa.plain(output.parent) and not output.exists(), "SEARX_WIN_OUTPUT")
    with tempfile.TemporaryDirectory(prefix=".nova10-searx-win-", dir=output.parent) as tmp:
        candidate = Path(tmp).resolve() / "candidate"
        qa.extract_verified_zip(cpython, candidate)
        pinned(candidate / "LICENSE.txt", CPYTHON_LICENSE_SHA)
        (candidate / "python314._pth").write_bytes(PTH)
        sources = candidate / "corresponding-source"
        sources.mkdir()
        count = source_inputs(upstream, candidate / "upstream", sources / "upstream.tar")
        patch_valkey(candidate / "upstream/searx/valkeydb.py")
        # Upstream's archive metadata hook avoids invoking Git from the
        # isolated runtime. Keep the exact generated source in both places.
        with (candidate / "upstream/searx/version_frozen.py").open("xb") as frozen:
            frozen.write((ROOT / "windows-version-frozen.py").read_bytes())
        for name in ("windows-inputs.json", "windows-valkey-diagnostics.patch", "requirements-windows-py314.lock", "windows-version-frozen.py"):
            shutil.copyfile(ROOT / name, sources / name)
        (sources / "NOTICE.txt").write_bytes(
            b"SearXNG is AGPL-3.0-or-later. Complete original source and local patch are retained separately.\n"
            b"CPython and wheel notices are retained in their own directories. QA staging only; no distribution or product authority.\n")
        records = 0
        for row in rows:
            archive = wheels / row["filename"]
            records += validate_wheel(archive, row)
            qa.extract_verified_zip(archive, candidate / "site", wheel=True)
        files = inventory(candidate)
        record = {"schema":"nova10.searxng-windows-stage.v1", "source_sha":SOURCE, "source_tree":TREE,
                  "cpython_sha256":CPYTHON_SHA, "lock_sha256":LOCK_SHA, "patch_sha256":PATCH_SHA,
                  "wheel_count":len(rows), "record_entries":records, "source_file_count":count, "frozen_version_sha256":FROZEN_SHA,
                  "windows_runtime_test":"NOT_RUN", "qa_only":True, "distribution_ready":False,
                  "product_authority":False, "files":files}
        raw = canonical(record)
        (candidate / "candidate-manifest.json").write_bytes(raw)
        manifest_sha = sha(raw)
        verify(candidate, manifest_sha)
        output.mkdir(exist_ok=False)
        for rel in sorted(files) + ["candidate-manifest.json"]:
            dest = output / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with (candidate / rel).open("rb") as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst, 1024**2)
        verify(output, manifest_sha)
        return {"manifest_sha256":manifest_sha,"files":len(files),"wheel_count":len(rows),
                "record_entries":records,"source_file_count":count,"windows_runtime_test":"NOT_RUN",
                "qa_only":True,"distribution_ready":False,"product_authority":False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--cpython", type=Path, required=True)
    parser.add_argument("--wheels", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stage(args.upstream.absolute(),args.cpython.absolute(),args.wheels.absolute(),args.output.absolute()), sort_keys=True))


if __name__ == "__main__":
    main()
