# Dosya Yolu: REPO_ROOT/tools/test_hf_ollama_import.py
# Amac: Pinned HF import gate ve gercek loopback sentetik motor
# Modul - Python Test | Version: 0.1.0
# Bagimli Oldugu Katman: Model Provider
import hashlib
import json
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from threading import Event,Thread
from types import SimpleNamespace
from unittest.mock import Mock,patch

from services.hf_snapshot_download import SnapshotError,stage_snapshot,_validate_manifest
from services.hf_model_manifest import Snapshot,SnapshotFile,SNAPSHOTS
from services.hf_ollama_import import import_snapshot,_engine_error
from services.web_workspace_ollama import LocalOllamaProvider

class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"runtime"/"model-providers"/"huggingface"
        model_store=Path(tmp.name)/"models";model_store.mkdir();(model_store/"blobs").mkdir()
        self.runtime=SimpleNamespace(models_dir=model_store,require_ready=Mock())
        self.cancel=Event()
        h=json.dumps({"weight":{"dtype":"F32","shape":[1],"data_offsets":[0,4]}}).encode()
        data={"config.json":b'{"architectures":["Qwen3ForCausalLM"],"model_type":"qwen3"}',
              "model.safetensors":len(h).to_bytes(8,"little")+h+b"abcd"}
        self.snapshot=Snapshot(SNAPSHOTS[0].repo,"a"*40,tuple(
            SnapshotFile(n,len(b),"sha256",hashlib.sha256(b).hexdigest()) for n,b in data.items()))
        self.directory=stage_snapshot(self.root,None,self.snapshot,self.cancel,Mock(),
            transport=lambda key,s,item,w,c,d:w(data[item.name]))
        self.tags=[{"name":"existing:latest","digest":"b"*64}]
        self.requests=[]
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def reply(self,status,body=b""):
                self.send_response(status);self.send_header("Content-Length",str(len(body)));self.end_headers()
                if self.command!="HEAD":self.wfile.write(body)
            def do_GET(self):
                outer.requests.append((self.command,self.path))
                data={"version":"0.40.26"} if self.path=="/api/version" else {"models":outer.tags}
                self.reply(200,json.dumps(data).encode())
            def do_HEAD(self):
                outer.requests.append((self.command,self.path))
                blob=outer.runtime.models_dir/"blobs"/self.path.split("/")[-1].replace(":","-")
                self.reply(200 if blob.is_file() else 404)
            def do_POST(self):
                outer.requests.append((self.command,self.path))
                raw=self.rfile.read(int(self.headers["Content-Length"]))
                if self.path.startswith("/api/blobs/"):
                    digest=self.path.split("/")[-1]
                    if digest!="sha256:"+hashlib.sha256(raw).hexdigest():
                        self.reply(400);return
                    (outer.runtime.models_dir/"blobs"/digest.replace(":","-")).write_bytes(raw)
                    self.reply(201);return
                fields=json.loads(raw)
                if self.path!="/api/create" or set(fields)!={"model","files","stream"}:
                    self.reply(400);return
                outer.tags.append({"name":fields["model"],"digest":"c"*64})
                self.reply(200,b'{"status":"writing manifest"}\n{"status":"success"}\n')
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        t=Thread(target=self.server.serve_forever,daemon=True);t.start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)

    def run_import(self):
        return import_snapshot(self.root,self.snapshot,self.runtime,self.cancel,Mock(),port=self.server.server_port)

    def test_public_native_fixture_manifest_is_well_formed(self):
        from tools.verify_hf_ollama_import import PUBLIC_QWEN
        _validate_manifest(PUBLIC_QWEN)
        self.assertEqual(PUBLIC_QWEN.repo,"hf-tiny-v2/tiny-random-Qwen3ForCausalLM")

    def test_combined_gguf_import_uses_only_derived_candidate(self):
        from services.hf_gguf_conversion import convert_snapshot
        from services.hf_ollama_import import convert_and_import_snapshot
        from services.hf_model_manifest import BY_REPO
        payload=self.root.parent/"gguf-converter/fixture";payload.mkdir(parents=True)
        installer=SimpleNamespace(root=payload.parent,install_dir=payload,
                                  manifest={"converter_commit":"fixture"})
        def runner(installed,work,model,arch,cancel,deadline,probe_only=False):
            if not probe_only:(work/"model.gguf").write_bytes(b"GGUF\x03\x00\x00\x00tensor")
        def converter(root,snapshot,installer,cancel,progress):
            return convert_snapshot(root,snapshot,installer,cancel,progress,runner=runner)
        with patch.dict(BY_REPO,{self.snapshot.repo:self.snapshot}), \
             patch("services.hf_gguf_conversion.verify_payload",return_value=payload):
            result=convert_and_import_snapshot(self.root,self.snapshot,self.runtime,installer,
                    self.cancel,Mock(),port=self.server.server_port,converter=converter)
            self.assertEqual(result["format"],"f16")
            self.assertEqual(result["GGUF_sha256"],hashlib.sha256(b"GGUF\x03\x00\x00\x00tensor").hexdigest())
            self.assertTrue(result["alias"].startswith("nova10-bilge-9b-base:"))
            self.assertEqual(sum(path.startswith("/api/blobs/") and cmd=="POST" for cmd,path in self.requests),1)
            self.assertTrue((self.root/self.directory/"ollama-import-candidate.json").is_file())
            with self.assertRaisesRegex(SnapshotError,"IMPORT_ALIAS_EXISTS"):
                convert_and_import_snapshot(self.root,self.snapshot,self.runtime,installer,
                            self.cancel,Mock(),port=self.server.server_port,converter=converter)
            self.assertEqual(self.tags[0]["name"],"existing:latest")

    def test_raw_import_disabled_until_gguf_product_gate(self):
        from services.hf_snapshot_download import SnapshotDownload
        service=SnapshotDownload(self.root.parents[2],runtime=self.runtime)
        self.assertFalse(service.import_available())
        with self.assertRaisesRegex(PermissionError,"IMPORT_CONVERSION_REQUIRED"):
            service.start_import(self.snapshot)
        self.assertEqual(_engine_error("MLX runtime is not available: private path"),"IMPORT_MLX_RUNTIME_UNAVAILABLE")
        self.assertEqual(_engine_error("unsupported MLX architecture: some detail"),"IMPORT_MLX_ARCHITECTURE_UNSUPPORTED")
        self.assertEqual(_engine_error("private path or key"),"IMPORT_ENGINE_REJECTED")

    def test_gguf_public_fixture_and_lock_sources(self):
        from tools.verify_hf_gguf_conversion import PUBLIC_QWEN_GGUF,LLAMA_COMMIT
        _validate_manifest(PUBLIC_QWEN_GGUF)
        self.assertEqual(LLAMA_COMMIT,"4762ad7316dcdec20016ab5985fb46a27902204d")
        self.assertEqual(PUBLIC_QWEN_GGUF.size_bytes,35383435)
        for platform in ("linux","windows"):
            lock=(Path(__file__).parent/"gguf-qa"/f"requirements-{platform}-py312.lock").read_text()
            self.assertIn("torch-2.6.0%2Bcpu-cp312-cp312-",lock)
            self.assertIn("--hash=sha256:",lock)

    def test_owned_blob_upload_create_inventory_and_no_overwrite(self):
        result=self.run_import()
        self.assertEqual(result["state"],"imported_inference_not_tested")
        self.assertTrue(result["alias"].startswith("nova10-bilge-9b-base:"))
        self.assertEqual(result["purpose"],"completion")
        self.assertEqual(self.tags[0]["name"],"existing:latest")
        self.assertTrue((self.root/self.directory/"ollama-import-candidate.json").is_file())
        self.assertEqual(len([x for x in self.requests if x[0]=="POST" and x[1].startswith("/api/blobs/")]),2)
        provider=LocalOllamaProvider(port=self.server.server_port)
        self.assertEqual(provider.inventory(),{"existing:latest":"b"*64})
        with self.assertRaises(ValueError):LocalOllamaProvider(result["alias"])
        before=list(self.tags)
        with self.assertRaisesRegex(SnapshotError,"IMPORT_ALIAS_EXISTS"):self.run_import()
        self.assertEqual(self.tags,before)

    def test_tampered_source_fails_before_blob_upload(self):
        file=self.root/self.directory/"model.safetensors"
        raw=file.read_bytes();file.write_bytes(raw[:-1]+b"x")
        with self.assertRaisesRegex(SnapshotError,"LOCAL_FILE_CHANGED"):self.run_import()
        self.assertFalse(any(method=="POST" for method,_ in self.requests))

    def test_cancel_and_missing_snapshot_no_engine_write(self):
        self.cancel.set()
        with self.assertRaisesRegex(SnapshotError,"CANCELLED"):self.run_import()
        self.assertFalse(any(method=="POST" for method,_ in self.requests))
