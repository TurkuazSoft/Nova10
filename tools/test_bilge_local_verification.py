# Dosya Yolu: REPO_ROOT/tools/test_bilge_local_verification.py
# Amac: Bilge ozel model kaynak/receipt/motor dogrulama regresyonlari
# Modul - Python Test | Version: 0.1.0
import hashlib
import json
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch

from services.hf_model_manifest import BY_REPO,SNAPSHOTS,Snapshot,SnapshotFile
from services.hf_snapshot_download import SnapshotError,stage_snapshot
from services.hf_gguf_conversion import _identity,conversion_directory
from services.bilge_local_verification import verify_specialized_model
from tools.local_model_import import MANIFEST_MEDIA,INDEX_MEDIA


class BilgeVerificationTests(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        base=Path(tmp.name).resolve();self.root=base/"runtime/model-providers/huggingface"
        self.cancel=Event();self.source=b"pinned fixture"
        self.snapshot=Snapshot(SNAPSHOTS[0].repo,"b"*40,(SnapshotFile("config.json",len(self.source),"sha256",self.hash(self.source)),))
        self.directory=self.root/stage_snapshot(self.root,None,self.snapshot,self.cancel,Mock(),transport=lambda k,s,i,w,c,d:w(self.source))
        self.installer=SimpleNamespace(manifest={"converter_commit":"fixture"})
        final=conversion_directory(self.root,self.snapshot,self.installer);final.mkdir(parents=True)
        self.gguf=b"GGUF\x03\x00\x00\x00weights";self.gguf_sha=self.hash(self.gguf)
        self.output=final/"model.gguf";self.output.write_bytes(self.gguf)
        conversion={**_identity(self.snapshot,self.installer),"GGUF_bytes":len(self.gguf),"GGUF_sha256":self.gguf_sha}
        (final/"conversion-receipt.json").write_text(json.dumps(conversion),encoding="utf-8")
        self.alias="nova10-bilge-9b-base:"+self.snapshot.revision[:12]+"-"+"a"*16
        models=base/"runtime/ollama/models";self.blobs=models/"blobs";self.blobs.mkdir(parents=True)
        self.runtime=SimpleNamespace(models_dir=models,require_ready=Mock())
        self.manifest=models/"manifests-v2/ollama.com/library"/self.alias.split(":")[0]/self.alias.split(":")[1]
        self.manifest.parent.mkdir(parents=True)
        self.doc={"schemaVersion":2,"mediaType":MANIFEST_MEDIA,
            "config":self.blob("application/vnd.docker.container.image.v1+json",b"{}"),
            "layers":[self.blob("application/vnd.ollama.image.model",self.gguf)]}
        self.manifest_digest=self.publish(self.doc)
        self.record={"repo":self.snapshot.repo,"revision":self.snapshot.revision,"alias":self.alias,
            "digest":self.manifest_digest,"purpose":"completion","state":"imported_inference_not_tested",
            "format":"f16","conversion":conversion,"GGUF_bytes":len(self.gguf),"GGUF_sha256":self.gguf_sha}
        self.marker=self.directory/"ollama-import-candidate.json";self.write_record()
        self.engine=Mock();self.engine._request.return_value={"version":"0.40.26"};self.engine.inventory.return_value={self.alias:self.manifest_digest}
        for p in (patch.dict(BY_REPO,{self.snapshot.repo:self.snapshot}),patch("services.bilge_local_verification.LocalOllamaProvider",return_value=self.engine)):
            p.start();self.addCleanup(p.stop)
    @staticmethod
    def hash(raw):return hashlib.sha256(raw).hexdigest()
    def blob(self,media,raw):
        digest=self.hash(raw);(self.blobs/("sha256-"+digest)).write_bytes(raw)
        return {"mediaType":media,"digest":"sha256:"+digest,"size":len(raw)}
    def publish(self,doc):
        raw=json.dumps(doc).encode();self.manifest.write_bytes(raw)
        return self.blob(MANIFEST_MEDIA,raw)["digest"][7:]
    def write_record(self):self.marker.write_text(json.dumps(self.record),encoding="utf-8")
    def verify(self):return verify_specialized_model(self.root,self.snapshot,self.runtime,self.installer,self.cancel,Mock())
    def test_exact_verified_model_read_only(self):
        before=self.marker.read_bytes();verified=self.verify()
        self.assertEqual(verified["state"],"verified_local_model");self.assertEqual(verified["alias"],self.alias)
        self.assertEqual(before,self.marker.read_bytes());self.engine._request.assert_called_once_with("GET","/api/version",timeout=3)
    def test_original_changed_and_gguf_changed_rejected(self):
        (self.directory/"config.json").write_bytes(b"X"*len(self.source))
        with self.assertRaisesRegex(SnapshotError,"LOCAL_FILE_CHANGED"):self.verify()
        (self.directory/"config.json").write_bytes(self.source);self.output.write_bytes(self.gguf[:-1]+b"X")
        with self.assertRaisesRegex(SnapshotError,"BILGE_RECEIPT_INVALID"):self.verify()
    def test_engine_blob_bytes_not_just_receipt(self):
        (self.blobs/("sha256-"+self.gguf_sha)).write_bytes(b"X"*len(self.gguf))
        with self.assertRaisesRegex(SnapshotError,"LOCAL_FILE_CHANGED"):self.verify()
    def test_engine_list_and_manifest_disagree(self):
        self.engine.inventory.return_value={self.alias:"c"*64};self.record["digest"]="c"*64;self.write_record()
        with self.assertRaisesRegex(SnapshotError,"BILGE_MANIFEST_MISMATCH"):self.verify()
    def test_v2_index_binds_selected_digest_and_content_address(self):
        self.doc.update(runner="llamacpp",format="gguf")
        selected=self.publish(self.doc)
        index={"schemaVersion":2,"mediaType":INDEX_MEDIA,"manifests":[{
            "mediaType":MANIFEST_MEDIA,"digest":"sha256:"+selected,"runner":"llamacpp","format":"gguf"}]}
        digest=self.publish(index);self.record["digest"]=digest;self.write_record()
        self.engine.inventory.return_value={self.alias:digest}
        self.assertEqual(self.verify()["digest"],digest)
        (self.blobs/("sha256-"+selected)).write_bytes(b"{}")
        with self.assertRaisesRegex(SnapshotError,"BILGE_VERIFICATION_FAILED"):self.verify()
    def test_other_model_layer_with_forged_manifest_and_receipt(self):
        self.doc["layers"]=[self.blob("application/vnd.ollama.image.model",b"other bytes")]
        digest=self.publish(self.doc);self.record["digest"]=digest;self.write_record();self.engine.inventory.return_value={self.alias:digest}
        with self.assertRaisesRegex(SnapshotError,"BILGE_MODEL_LAYER_MISMATCH"):self.verify()
    def test_corrupt_v2_never_downgrades(self):
        legacy=self.runtime.models_dir/"manifests/registry.ollama.ai/library"/self.manifest.parent.name/self.manifest.name
        legacy.parent.mkdir(parents=True);legacy.write_bytes(self.manifest.read_bytes());self.manifest.write_bytes(b"{}")
        with self.assertRaisesRegex(SnapshotError,"BILGE_VERIFICATION_FAILED"):self.verify()
    def test_alias_cannot_be_arbitrary_and_cancelled(self):
        self.record["alias"]="smollm2:135m";self.write_record()
        with self.assertRaisesRegex(SnapshotError,"BILGE_RECEIPT_INVALID"):self.verify()
        self.cancel.set()
        with self.assertRaises(SnapshotError):self.verify()
