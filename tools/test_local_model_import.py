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
import sys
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
        self.plain_manifest=self.manifest.read_bytes()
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
        v2.parent.mkdir(parents=True,exist_ok=True)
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

    def v2_index_fixture(self, *, symlink=False, mutate=None):
        self.manifest.write_bytes(self.plain_manifest)
        v2,_=self.v2_fixture()
        doc=json.loads(v2.read_bytes())
        doc.update(runner="llamacpp",format="gguf")
        child=json.dumps(doc,separators=(",",":")).encode()
        digest=hashlib.sha256(child).hexdigest()
        blobs=self.source/"blobs"
        (blobs/("sha256-"+digest)).write_bytes(child)
        ref={"mediaType":doc["mediaType"],"digest":"sha256:"+digest,
             "runner":"llamacpp","format":"gguf"}
        index={"schemaVersion":2,"mediaType":"application/vnd.ollama.manifest.list.v2+json",
               "manifests":[ref,{"mediaType":doc["mediaType"],"digest":"sha256:"+"b"*64,
                                  "runner":"mlx","format":"safetensors"}]}
        if mutate: mutate(index)
        raw=json.dumps(index,separators=(",",":")).encode()
        index_digest=hashlib.sha256(raw).hexdigest()
        (blobs/("sha256-"+index_digest)).write_bytes(raw)
        if symlink:
            v2.unlink()
            v2.symlink_to("../../../../blobs/sha256-"+index_digest)
        else:
            v2.write_bytes(raw)
        return v2,digest,index_digest,child

    def test_v2_index_imports_only_exact_local_gguf(self):
        v2,digest,index_digest,child=self.v2_index_fixture()
        source,model=self.candidate()
        self.assertEqual(model.digest,digest)
        self.assertEqual(model.source_manifest_digest,index_digest)
        self.assertNotIn("sha256:"+"b"*64,dict(model.blobs))
        old_index=v2.read_bytes()
        copy_model(source,self.dest,model,lambda *a:None,Event())
        self.assertEqual(v2.read_bytes(),old_index)
        self.assertEqual((self.dest/v2.relative_to(source)).read_bytes(),child)
        self.assertEqual((self.dest/"blobs"/("sha256-"+digest)).read_bytes(),child)
        self.assertFalse((self.dest/"blobs"/("sha256-"+index_digest)).exists())
        _,reimport=inspect_store(str(self.dest),self.root/"other")
        self.assertEqual([m.digest for m in reimport],[digest])

    @unittest.skipIf(sys.platform=="win32","POSIX vendor manifest symlink")
    def test_v2_exact_posix_manifest_link_without_dereference(self):
        v2,digest,index_digest,child=self.v2_index_fixture(symlink=True)
        source,model=self.candidate()
        self.assertEqual(model.digest,digest)
        copy_model(source,self.dest,model,lambda *a:None,Event())
        self.assertTrue(v2.is_symlink())
        self.assertEqual((self.dest/v2.relative_to(source)).read_bytes(),child)
        self.assertFalse((self.dest/v2.relative_to(source)).is_symlink())
        # No fallback even for a plausible but external blob target.
        v2.unlink()
        v2.symlink_to(str(self.source/"blobs"/("sha256-"+index_digest)))
        self.assertEqual(inspect_store(str(self.source),self.dest)[1],())
        # Even an exactly shaped named link may not lead via a redirected blob.
        v2.unlink();v2.symlink_to("../../../../blobs/sha256-"+index_digest)
        index_blob=self.source/"blobs"/("sha256-"+index_digest)
        external=self.root/"external-manifest.json"
        external.write_bytes(index_blob.read_bytes())
        index_blob.unlink();index_blob.symlink_to(external)
        self.assertEqual(inspect_store(str(self.source),self.dest)[1],())

    def test_v2_index_rejects_duplicate_missing_and_remote_variants(self):
        for mutate in (lambda d:d["manifests"].append(d["manifests"][0]),
                       lambda d:d["manifests"].pop(0),
                       lambda d:d["manifests"][0].update(urls=["https://example.invalid/model"]),
                       lambda d:d["manifests"][0].update(digest="sha256:"+"c"*64)):
            with self.subTest(mutate=mutate):
                self.v2_index_fixture(mutate=mutate)
                self.assertEqual(inspect_store(str(self.source),self.dest)[1],())

    def test_v2_index_changed_or_corrupt_child_fail_closed(self):
        v2,digest,index_digest,child=self.v2_index_fixture()
        source,model=self.candidate()
        # New, otherwise valid index referencing exact same GGUF but changed sibling.
        old=json.loads(v2.read_bytes())
        old["manifests"][1]["digest"]="sha256:"+"d"*64
        raw=json.dumps(old,separators=(",",":")).encode()
        (source/"blobs"/("sha256-"+hashlib.sha256(raw).hexdigest())).write_bytes(raw)
        v2.write_bytes(raw)
        with self.assertRaisesRegex(ModelImportError,"MODEL_IMPORT_SOURCE_CHANGED"):
            copy_model(source,self.dest,model,lambda *a:None,Event())
        (source/"blobs"/("sha256-"+digest)).write_bytes(b"x"*len(child))
        self.assertEqual(inspect_store(str(source),self.dest)[1],())

    def test_cancel_before_publish(self):
        source,model=self.candidate()
        cancel=Event();cancel.set()
        with self.assertRaisesRegex(ModelImportError,"MODEL_IMPORT_CANCELLED"):
            copy_model(source,self.dest,model,lambda *a:None,cancel)
        self.assertFalse((self.dest/"manifests"/"registry.ollama.ai"/"library"/"example"/"latest").exists())


if __name__=="__main__":
    unittest.main()
