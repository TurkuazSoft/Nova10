# Dosya Yolu: REPO_ROOT/tools/test_local_model_import.py
# Amac: Yerel Ollama model kopyalama, blob/manifest butunlugu ve guvenli yol
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik model dosyalari; gercek agirlik veya inference degil
# Bagimli Oldugu Katman: Tool | Test

import hashlib
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest

from tools.local_model_import import inspect_store,copy_model,ModelImportError
from tools.portable_ollama import PortableOllamaError


def source_fixture(root, *, name="example", tag="latest"):
    source=Path(root)/"old"/"models"
    blobs=source/"blobs";blobs.mkdir(parents=True,exist_ok=True)
    path=source/"manifests"/"registry.ollama.ai"/"library"/name/tag
    path.parent.mkdir(parents=True,exist_ok=True)
    def descriptor(media,raw):
        digest=hashlib.sha256(raw).hexdigest()
        (blobs/("sha256-"+digest)).write_bytes(raw)
        return {"mediaType":media,"digest":"sha256:"+digest,"size":len(raw)}
    doc={"schemaVersion":2,"mediaType":"application/vnd.docker.distribution.manifest.v2+json",
         "config":descriptor("application/vnd.docker.container.image.v1+json",b"{}"),
         "layers":[descriptor("application/vnd.ollama.image.model",b"synthetic weights")]}
    path.write_text(json.dumps(doc,separators=(",",":")),"utf-8")
    return source,path


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.source,self.manifest=source_fixture(self.root)
        self.dest=self.root/"app"/"runtime"/"ollama"/"models"
        self.dest.mkdir(parents=True)

    def candidate(self):
        source,models=inspect_store(str(self.source),self.dest)
        self.assertEqual(len(models),1)
        return source,models[0]

    def test_copy_preserves_read_only_source_and_reuses_verified_blob(self):
        source,model=self.candidate()
        source_hash={p.relative_to(source).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in source.rglob("*") if p.is_file()}
        copy_model(source,self.dest,model,lambda *a:None,Event())
        copied=self.dest/"manifests"/"registry.ollama.ai"/"library"/"example"/"latest"
        self.assertEqual(copied.read_bytes(),self.manifest.read_bytes())
        self.assertEqual(source_hash,{p.relative_to(source).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in source.rglob("*") if p.is_file()})
        blob=next((self.dest/"blobs").iterdir())
        before=blob.stat().st_mtime_ns
        copy_model(source,self.dest,model,lambda *a:None,Event())
        self.assertEqual(blob.stat().st_mtime_ns,before)

    def test_changed_manifest_blocks_copy_and_never_overwrites(self):
        source,model=self.candidate()
        self.manifest.write_bytes(self.manifest.read_bytes()+b" ")
        with self.assertRaisesRegex(ModelImportError,"MODEL_IMPORT_SOURCE_CHANGED"):
            copy_model(source,self.dest,model,lambda *a:None,Event())
        self.assertFalse((self.dest/"manifests").exists())

    def test_corrupt_blob_no_published_manifest(self):
        source,model=self.candidate()
        digest,size=model.blobs[-1]
        (source/"blobs"/digest.replace(":","-")).write_bytes(b"x"*size)
        with self.assertRaisesRegex(ModelImportError,"MODEL_IMPORT_BLOB_HASH"):
            copy_model(source,self.dest,model,lambda *a:None,Event())
        self.assertFalse((self.dest/"manifests"/"registry.ollama.ai"/"library"/"example"/"latest").exists())

    def test_remote_layer_and_nonstore_denied(self):
        data=json.loads(self.manifest.read_text())
        data["layers"][0]["mediaType"]="application/vnd.ollama.image.remote"
        self.manifest.write_text(json.dumps(data))
        self.assertEqual(inspect_store(str(self.source),self.dest)[1],())
        with self.assertRaises(ModelImportError):
            inspect_store(str(self.root),self.dest)
        with self.assertRaises(ModelImportError):
            inspect_store("relative/models",self.dest)
        with self.assertRaises(ModelImportError):
            inspect_store(str(self.source),self.source)

    def test_native_registry_manifest_shape_and_scan_diagnostics(self):
        # Registry descriptor shape; synthetic reduced-size payloads.
        blobs=self.source/"blobs"
        manifest=self.source/"manifests"/"registry.ollama.ai"/"library"/"smollm2"/"135m"
        manifest.parent.mkdir(parents=True)
        descriptors=[
            ("application/vnd.docker.container.image.v1+json","b0f58c4c1a3ca56f34a7673b353d7d09b773a1abce00451a58d5ebd2541331cf",561),
            ("application/vnd.ollama.image.model","f535f83ec568d040f88ddc04a199fa6da90923bbb41d4dcaed02caa924d6ef57",270885952),
            ("application/vnd.ollama.image.system","fbacade46b4da804e0398c339c64b944d4b954452adf77cf050b49420116129e",68),
            ("application/vnd.ollama.image.template","d502d55c1d609104ae6127aee92eb940e51e15c56dfb26dbd067e2771ee746f1",675),
            ("application/vnd.ollama.image.license","58d1e17ffe5109a7ae296caafcadfdbe6a7d176f0bc4ab01e12a689b0499d8bd",11357),
            ("application/vnd.ollama.image.params","f02dd72bb2423204352eabc5637b44d79d17f109fdb510a7c51455892aa2d216",59),
        ]
        descriptions=[]
        for med,digest,size in descriptors:
            # Limit synthetic large payload allocation on Windows.
            size=min(size,1024)
            (blobs/("sha256-"+digest)).write_bytes(b"x"*size)
            descriptions.append({"mediaType":med,"digest":"sha256:"+digest,"size":size})
        doc={"schemaVersion":2,"mediaType":"application/vnd.docker.distribution.manifest.v2+json",
             "config":descriptions[0],"layers":descriptions[1:]}
        manifest.write_text(json.dumps(doc))
        diagnostic={}
        _,models=inspect_store(str(self.source),self.dest,diagnostics=diagnostic)
        self.assertIn("smollm2:135m",[m.id for m in models])
        self.assertEqual(diagnostic["manifest_count"],2)
        self.assertEqual(diagnostic["accepted"],2)

    def v2_fixture(self):
        # Ollama v0.40.26 manifest/paths.go + manifest/manifest.go:
        # Windows copies the exact manifest to manifests-v2/ollama.com;
        # the legacy tree contains a downgrade anchor with one extra layer.
        raw=self.manifest.read_bytes()
        digest=hashlib.sha256(raw).hexdigest()
        v2=self.source/"manifests-v2"/"ollama.com"/"library"/"example"/"latest"
        v2.parent.mkdir(parents=True)
        v2.write_bytes(raw)
        (self.source/"blobs"/("sha256-"+digest)).write_bytes(raw)
        doc=json.loads(raw)
        doc["layers"].append({"mediaType":"application/vnd.docker.distribution.manifest.v2+json",
                              "digest":"sha256:"+digest,"size":len(raw)})
        self.manifest.write_text(json.dumps(doc))
        return v2,digest

    def test_v2_windows_manifest_precedes_legacy_downgrade_anchor(self):
        v2,digest=self.v2_fixture()
        diagnostic={}
        source,models=inspect_store(str(self.source),self.dest,diagnostics=diagnostic)
        self.assertEqual(len(models),1)
        self.assertEqual(models[0].digest,digest)
        self.assertEqual(models[0].store,"manifests-v2")
        self.assertEqual(diagnostic["manifest_count"],2)
        source_hash={p.relative_to(source).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in source.rglob("*") if p.is_file()}
        copy_model(source,self.dest,models[0],lambda *a:None,Event())
        self.assertEqual((self.dest/v2.relative_to(source)).read_bytes(),v2.read_bytes())
        self.assertEqual((self.dest/"blobs"/("sha256-"+digest)).read_bytes(),v2.read_bytes())
        self.assertFalse((self.dest/"manifests").exists())
        self.assertEqual(source_hash,{p.relative_to(source).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                                     for p in source.rglob("*") if p.is_file()})

    def test_invalid_v2_no_downgrade_fallback(self):
        v2,digest=self.v2_fixture()
        # Even a valid legacy manifest must not override the authoritative v2 value.
        self.manifest.write_bytes(v2.read_bytes())
        (self.source/"blobs"/("sha256-"+digest)).write_bytes(b"invalid")
        self.assertEqual(inspect_store(str(self.source),self.dest)[1],())

    def test_v2_only_store(self):
        v2,digest=self.v2_fixture()
        self.manifest.unlink()
        import shutil
        shutil.rmtree(self.source/"manifests")
        _,models=inspect_store(str(self.source),self.dest)
        self.assertEqual([m.digest for m in models],[digest])

    def test_cancel_before_publish(self):
        source,model=self.candidate()
        cancel=Event();cancel.set()
        with self.assertRaisesRegex(ModelImportError,"MODEL_IMPORT_CANCELLED"):
            copy_model(source,self.dest,model,lambda *a:None,cancel)
        self.assertFalse((self.dest/"manifests"/"registry.ollama.ai"/"library"/"example"/"latest").exists())


if __name__=="__main__":
    unittest.main()
