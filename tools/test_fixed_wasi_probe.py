# Dosya Yolu: REPO_ROOT/tools/test_fixed_wasi_probe.py
# Amac: Sabit WASI QA girdi pinleri ve archive sınırı; native proof ayri
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import tarfile
import zipfile
from tools import verify_fixed_wasi as qa


class FixedWasiInputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_wrong_hash_is_refused_before_extract(self):
        fake = self.root / "sdk.zip"
        fake.write_bytes(b"untrusted")
        with self.assertRaisesRegex(RuntimeError, "WASI_QA_ARCHIVE_HASH"):
            qa.extract_sdk(fake, "Windows", self.root / "out")
        self.assertFalse((self.root / "out").exists())

    def test_local_archive_copy_refuses_unpinned_bytes(self):
        source=self.root/"foreign.zip";source.write_bytes(b"not SDK")
        work=self.root/"work";work.mkdir()
        with self.assertRaisesRegex(RuntimeError,"WASI_QA_ARCHIVE_HASH"):
            qa.copy_pinned_archive(source,work,"Windows")
        self.assertEqual(list(work.iterdir()),[])

    def test_exact_archive_paths_and_denials(self):
        self.assertEqual(qa.archive_path("sdk/include/wasm.h", "sdk").as_posix(), "include/wasm.h")
        for name in ("sdk/../outside", "sdk//include/a.h", "sdk/./a", "/sdk/a", "other/a",
                     "sdk/a:stream", "sdk\\include\\a.h", "sdk/ınvalid"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(RuntimeError, "WASI_QA_ARCHIVE_PATH"):
                    qa.archive_path(name, "sdk")
        self.assertFalse(qa.selected_path(Path("min/lib/libwasmtime.so"), ("lib/libwasmtime.so",)))
        self.assertFalse(qa.selected_path(Path("lib/libwasmtime.a"), ("lib/libwasmtime.so",)))
        self.assertTrue(qa.selected_path(Path("include/wasi.h"), ("lib/libwasmtime.so",)))

    def test_zip_duplicate_link_and_traversal_refused(self):
        name, pin, _ = qa.PINS["Windows"]
        prefix = name.removesuffix(".zip")
        for i, members in enumerate((
            [(prefix+"/include/wasi.h",b"one"), (prefix+"/include/WASI.H",b"two")],
            [(prefix+"/../other",b"outside")],
        )):
            archive=self.root/f"fake{i}.zip"
            with zipfile.ZipFile(archive,"w") as z:
                for path,data in members:
                    z.writestr(path,data)
            with patch.object(qa,"verify_archive",return_value=pin):
                with self.assertRaisesRegex(RuntimeError,"WASI_QA_ARCHIVE_(DUPLICATE|PATH)"):
                    qa.extract_sdk(archive,"Windows",self.root/f"sdk{i}")
        archive=self.root/"link.zip"
        zinfo=zipfile.ZipInfo(prefix+"/include/linked.h");zinfo.create_system=3
        zinfo.external_attr=0o120777<<16
        with zipfile.ZipFile(archive,"w") as z:z.writestr(zinfo,b"../../outside")
        with patch.object(qa,"verify_archive",return_value=pin):
            with self.assertRaisesRegex(RuntimeError,"WASI_QA_ARCHIVE_TYPE"):
                qa.extract_sdk(archive,"Windows",self.root/"sdk-link")
        self.assertFalse((self.root/"other").exists())

    def test_tar_link_refused_even_if_not_selected(self):
        name,pin,_=qa.PINS["Linux"]
        archive=self.root/"link.tar.xz"
        info=tarfile.TarInfo(name.removesuffix(".tar.xz")+"/unselected")
        info.type=tarfile.SYMTYPE;info.linkname="../outside"
        with tarfile.open(archive,"w:xz") as t:t.addfile(info)
        with patch.object(qa,"verify_archive",return_value=pin):
            with self.assertRaisesRegex(RuntimeError,"WASI_QA_ARCHIVE_TYPE"):
                qa.extract_sdk(archive,"Linux",self.root/"sdk")

    def test_fixed_scope_no_ambient_authority(self):
        source=qa.C_FIXTURE.read_text("utf-8")
        self.assertNotIn("wasi_config_inherit_network(",source)
        self.assertNotIn("wasi_config_inherit_env(",source)
        self.assertNotIn("wasi_config_inherit_argv(",source)
        self.assertNotIn("wasmtime_context_set_wasi_http(",source)
        self.assertIn("WASMTIME_TRAP_CODE_OUT_OF_FUEL",source)
        self.assertIn("wasmtime_store_limiter",source)
        self.assertIn("WASMTIME_STRATEGY_CRANELIFT",source)
        self.assertEqual(len(qa.PINS),2)

    def test_ci_uses_exact_candidate_marker_not_pr_merge_subject(self):
        workflow=(qa.ROOT.parent/".github/workflows/ci.yml").read_text("utf-8")
        step=workflow.split("Checkout exact development source for fixed WASI QA",1)[1].split("  dependency-review:",1)[0]
        self.assertIn("ref: ${{ github.event.pull_request.head.sha || github.sha }}",step)
        self.assertIn("working-directory: fixed-wasi-qa-source",step)
        self.assertIn("WASI_QA_EXACT_SOURCE_MISMATCH",step)
        self.assertIn("python -B -m tools.verify_fixed_wasi",step)

    def test_explicit_msvc_layout_does_not_invoke_batch_and_matches_sdk(self):
        vs=self.root/"VS";kits=self.root/"Windows Kits/10"
        vf=vs/"VC/Auxiliary/Build/Microsoft.VCToolsVersion.default.txt";vf.parent.mkdir(parents=True);vf.write_text("14.50.12345\n")
        tools=vs/"VC/Tools/MSVC/14.50.12345"
        b=tools/"bin/Hostx64/x64";b.mkdir(parents=True)
        for file in ("cl.exe","link.exe"):(b/file).write_bytes(b"synthetic")
        for directory in (tools/"include",tools/"lib/x64"):
            directory.mkdir(parents=True)
        for ver in ("10.0.100.0","10.0.200.0"):
            for directory in ("ucrt","shared","um"):(kits/"Include"/ver/directory).mkdir(parents=True)
        for directory in ("ucrt/x64","um/x64"):(kits/"Lib/10.0.100.0"/directory).mkdir(parents=True)
        original={"PATH":"old"}
        compiler,env=qa.msvc_layout(vs,kits,original)
        self.assertEqual(compiler,str(b/"cl.exe"))
        self.assertIn("10.0.100.0",env["INCLUDE"])
        self.assertNotIn("10.0.200.0",env["INCLUDE"])
        self.assertIn("10.0.100.0",env["LIB"])
        self.assertEqual(original,{"PATH":"old"})
