# Dosya Yolu: REPO_ROOT/tools/test_hf_gguf_conversion.py
# Amac: Snapshot copy/receipt/reuse/iptal + native conversion gate regresyonu
# Modul - Python Test | Version: 0.1.0
import hashlib
import json
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch

from services.hf_model_manifest import Snapshot,SnapshotFile,SNAPSHOTS,BY_REPO
from services.hf_snapshot_download import stage_snapshot,SnapshotError
from services.hf_gguf_conversion import convert_snapshot,conversion_directory
from tools.portable_gguf_converter import ConverterError


class ProductConversionTests(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.root=root/"runtime/model-providers/huggingface"
        self.cancel=Event()
        h=json.dumps({"weight":{"dtype":"F32","shape":[1],"data_offsets":[0,4]}}).encode()
        self.data={"config.json":b'{"architectures":["Qwen3ForCausalLM"],"model_type":"qwen3"}',
              "model.safetensors":len(h).to_bytes(8,"little")+h+b"abcd"}
        self.snapshot=Snapshot(SNAPSHOTS[0].repo,"b"*40,tuple(
            SnapshotFile(n,len(b),"sha256",hashlib.sha256(b).hexdigest()) for n,b in self.data.items()))
        self.directory=self.root/stage_snapshot(self.root,None,self.snapshot,self.cancel,Mock(),
            transport=lambda key,s,item,w,c,d:w(self.data[item.name]))
        # Test-only payload verification; real Windows runner uses exact pins.
        payload=self.root.parent/"gguf-converter/fixture";payload.mkdir(parents=True)
        self.installer=SimpleNamespace(root=payload.parent,install_dir=payload,
                                       manifest={"converter_commit":"fixture"})
        self.patches=[patch.dict(BY_REPO,{self.snapshot.repo:self.snapshot}),
            patch("services.hf_gguf_conversion.verify_payload",return_value=payload)]
        for p in self.patches:p.start();self.addCleanup(p.stop)
        self.calls=[]
    def runner(self,installed,work,model,arch,cancel,deadline,probe_only=False):
        self.calls.append(probe_only)
        self.assertEqual(arch,"qwen3")
        if probe_only:
            self.assertEqual((work/"model.gguf").read_bytes(),b"GGUF\x03\x00\x00\x00tensor")
            return
        self.assertEqual({p.name for p in model.iterdir()},set(self.data))
        for n,b in self.data.items():self.assertEqual((model/n).read_bytes(),b)
        (work/"model.gguf").write_bytes(b"GGUF\x03\x00\x00\x00tensor")
    def run_conversion(self,**kw):
        return convert_snapshot(self.root,self.snapshot,self.installer,self.cancel,Mock(),runner=kw.get("runner",self.runner))
    def test_exact_source_copy_published_receipt_and_reuse(self):
        (self.directory/"ignored.py").write_text("not copied")
        first=self.run_conversion()
        self.assertEqual(first["architecture"],"qwen3")
        self.assertEqual(first["format"],"f16")
        final=conversion_directory(self.root,self.snapshot,self.installer)
        self.assertEqual({p.name for p in final.iterdir()},{"model.gguf","conversion-receipt.json"})
        self.assertEqual(first,self.run_conversion())
        self.assertEqual(self.calls,[False,True])
        self.assertTrue((self.directory/"ignored.py").exists())
        (final/"model.gguf").write_bytes(b"GGUF\x03\x00\x00\x00tamper")
        with self.assertRaisesRegex(SnapshotError,"CONVERTER_RECEIPT_INVALID"):self.run_conversion()
        self.assertEqual((final/"model.gguf").read_bytes(),b"GGUF\x03\x00\x00\x00tamper")
    def test_source_changed_denied_before_runner(self):
        (self.directory/"model.safetensors").write_bytes(self.data["model.safetensors"][:-1]+b"x")
        with self.assertRaisesRegex(SnapshotError,"LOCAL_FILE_CHANGED"):self.run_conversion()
        self.assertEqual(self.calls,[])
    def test_cancel_and_bad_output_never_publish(self):
        def cancelled(*args):
            self.cancel.set();raise ConverterError("CONVERTER_CANCELLED")
        with self.assertRaisesRegex(SnapshotError,"CONVERTER_CANCELLED"):self.run_conversion(runner=cancelled)
        self.assertFalse(conversion_directory(self.root,self.snapshot,self.installer).exists())
        self.cancel.clear()
        def invalid(installed,work,*args):
            (work/"model.gguf").write_bytes(b"not a GGUF")
        with self.assertRaisesRegex(SnapshotError,"CONVERTER_OUTPUT_FORMAT"):self.run_conversion(runner=invalid)
        self.assertFalse(conversion_directory(self.root,self.snapshot,self.installer).exists())
    def test_disk_and_unpinned_snapshot_denied(self):
        with patch("services.hf_gguf_conversion.shutil.disk_usage",return_value=SimpleNamespace(free=1)):
            with self.assertRaisesRegex(SnapshotError,"CONVERTER_DISK_SPACE"):self.run_conversion()
        equivalent=Snapshot(self.snapshot.repo,self.snapshot.revision,self.snapshot.files)
        with self.assertRaisesRegex(SnapshotError,"CONVERTER_MODEL_DENIED"):
            convert_snapshot(self.root,equivalent,self.installer,self.cancel,Mock(),runner=self.runner)
        self.assertEqual(self.calls,[])


    def test_conversion_metadata_available_without_native_process_dependencies(self):
        import subprocess
        import sys
        root=Path(__file__).resolve().parents[1]
        code=("import sys;sys.modules['psutil']=None;"
              "from services.hf_gguf_conversion import convert_snapshot;"
              "from tools.portable_ollama_process import _kernel;"
              "from tools.verify_hf_ollama_import import verify_converter_job_cancellation;"
              "assert callable(convert_snapshot) and callable(_kernel) and callable(verify_converter_job_cancellation)")
        result=subprocess.run([sys.executable,"-S","-B","-c",code],cwd=root,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=10)
        self.assertEqual(result.returncode,0)
