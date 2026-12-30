# Dosya Yolu: REPO_ROOT/tools/test_portable_gguf_converter.py
# Amac: Converter varlik/payload pinleri, path sinirlari ve owner prepare state
# Modul - Python Test | Version: 0.1.0
# Bagimli Oldugu Katman: Model Provider
import hashlib
import io
from pathlib import Path
import tempfile
from threading import Event
from unittest import TestCase
import zipfile

from tools.portable_gguf_converter import (_Extractor,_parts,_wheel,ConverterError,load_manifest,verify_payload,
                                           inventory_digest)
from services.hf_converter_runtime import ConverterPreparation

class ConverterTests(TestCase):
    def test_manifest_and_payload_pinned(self):
        m=load_manifest()
        self.assertEqual(len(m["wheels"]),27)
        self.assertEqual(m["payload"],{"files":21962,"bytes":737337348,
            "sha256":"7a9f61c50a899d347e429e418b8f2d59d0753152cc654ef12e330c7dc6424daf"})
        self.assertEqual(sum(a["size"] for a in [m["python"],m["source"],*m["wheels"]]),244172301)
        with tempfile.TemporaryDirectory() as tmp:
            bad=Path(tmp)/"manifest.json";bad.write_text("{}")
            with self.assertRaisesRegex(ConverterError,"CONVERTER_MANIFEST_CHANGED"):load_manifest(bad)

    def test_extract_rejects_traversal_and_case_collision(self):
        for path in ("../bad","C:/bad","/absolute","x/CON.txt","x/a\\b","x/..","x/trailing."):
            with self.assertRaises(ConverterError):_parts(path)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"payload";root.mkdir()
            e=_Extractor(root,Event())
            e.add(("deps","Foo.py"),io.BytesIO(b"a"),1)
            with self.assertRaises(ConverterError):e.add(("deps","foo.py"),io.BytesIO(b"b"),1)
            with self.assertRaises(ConverterError):e.add(("Deps","Bar.py"),io.BytesIO(b"b"),1)
            self.assertEqual((root/"deps/Foo.py").read_bytes(),b"a")

    def test_wheel_data_not_importable_and_verify_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);wheel=base/"fixture.whl";payload=base/"payload";payload.mkdir()
            with zipfile.ZipFile(wheel,"w") as archive:
                archive.writestr("package/__init__.py",b"abc")
                archive.writestr("package-0.1.data/scripts/tool.py",b"def")
                archive.writestr("package-0.1.data/purelib/other.py",b"ghi")
            e=_Extractor(payload,Event());_wheel(e,wheel)
            self.assertTrue((payload/"deps/package/__init__.py").is_file())
            self.assertTrue((payload/"wheel-data/package-0.1.data/scripts/tool.py").is_file())
            self.assertFalse((payload/"deps/tool.py").exists())
            self.assertTrue((payload/"deps/other.py").is_file())
            manifest={"payload":{"bytes":e.total,"files":len(e.files),"sha256":inventory_digest(e.files)}}
            self.assertEqual(verify_payload(payload,manifest,Event()),payload)
            (payload/"deps/other.py").write_bytes(b"xxx")
            with self.assertRaisesRegex(ConverterError,"CONVERTER_PAYLOAD_CHANGED"):verify_payload(payload,manifest,Event())

    def test_prepare_cancelled_and_no_global_install(self):
        class Fake:
            manifest=load_manifest()
            def status(self):return "absent"
            def prepare(self,cancel,progress):
                progress("downloading",1,2)
                cancel.wait(2)
                raise ConverterError("CONVERTER_CANCELLED")
        svc=ConverterPreparation(Path("."),installer=Fake())
        self.assertEqual(svc.status()["phase"],"absent")
        svc.start()
        self.assertTrue(svc.busy())
        with self.assertRaises(PermissionError):svc.start()
        svc.cancel();svc._worker.join(3)
        self.assertEqual(svc.status()["phase"],"cancelled")

    def test_qa_metadata_probe_uses_selected_architecture_and_bounded_errors(self):
        from tools.verify_hf_gguf_conversion import _probe_arguments,_converter_failure
        root=Path("fixture")
        for arch in ("qwen3","gemma3"):
            for deps in (None,root/"deps"):
                args=_probe_arguments(root/"python.exe",root/"source",root/"file.gguf",arch,deps)
                self.assertEqual(args[-1],arch)
                self.assertIn("==sys.argv[3]",args[args.index("-c")+1])
        self.assertEqual(_converter_failure(b"private path WinError 126 private token"),"DLL_MISSING")
        self.assertEqual(_converter_failure(b"unrecognized private data"),"CONVERTER_REJECTED")
        self.assertEqual(_converter_failure(b"ModuleNotFoundError: private module"),"MODULE_MISSING")


    def test_qa_portable_bootstrap_reports_only_module_and_payload_frames(self):
        import subprocess
        import sys
        from tools.verify_hf_gguf_conversion import _PORTABLE_BOOT, _portable_diagnostic
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);deps=root/"deps";deps.mkdir()
            source=root/"source";source.mkdir()
            script=source/"convert_hf_to_gguf.py"
            script.write_text("import nova10_qa_fixture_missing_module\n",encoding="utf-8")
            run=subprocess.run([sys.executable,"-I","-B","-c",_PORTABLE_BOOT,str(deps),str(script)],
                               stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=10)
            self.assertEqual(run.returncode,1)
            records=_portable_diagnostic(run.stdout)
            self.assertIn("QA_GGUF_IMPORT_EXCEPTION ModuleNotFoundError nova10_qa_fixture_missing_module",records)
            self.assertIn("QA_GGUF_PINNED_FRAME source convert_hf_to_gguf.py 1",records)
            self.assertNotIn(str(root),run.stdout.decode())
            self.assertEqual(_portable_diagnostic(b"QA_GGUF_IMPORT_EXCEPTION ImportError /private/path\nsecret token"),[])
            script.write_text("raise SystemExit(0)\n",encoding="utf-8")
            good=subprocess.run([sys.executable,"-I","-B","-c",_PORTABLE_BOOT,str(deps),str(script)],
                                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=10)
            self.assertEqual(good.returncode,0)


    def test_fixed_converter_identity_and_cache_do_not_require_windows_pwd(self):
        # Simulate the exact native failure, without using actual account identity.
        import os
        import subprocess
        import sys
        from unittest.mock import patch
        from tools.portable_gguf_converter import conversion_environment
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.dict(os.environ,{"USERNAME":"private-account","HF_TOKEN":"private-token",
                                       "TORCHINDUCTOR_CACHE_DIR":"private-cache","USER":"private-user"}):
                env=conversion_environment(Path(sys.executable),root/"home",root/"temp")
            self.assertEqual(env["USERNAME"],"nova10-converter")
            self.assertEqual(env["TORCHINDUCTOR_CACHE_DIR"],str(root/"temp/torchinductor"))
            self.assertNotIn("HF_TOKEN",env)
            self.assertNotIn("USER",env)
            self.assertNotIn("private-account",env.values())
            self.assertEqual(env["HF_HUB_OFFLINE"],"1")
            code="import sys,getpass;sys.modules['pwd']=None;assert getpass.getuser()=='nova10-converter'"
            result=subprocess.run([sys.executable,"-I","-B","-c",code],env=env,
                                  stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=10)
            self.assertEqual(result.returncode,0)
