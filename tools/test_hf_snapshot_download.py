# Dosya Yolu: REPO_ROOT/tools/test_hf_snapshot_download.py
# Amac: Sabit manifest ve staged HF snapshot kabul testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik HTTP, disk, digest, iptal ve owner erisim kontrolleri
# Bagimli Oldugu Katman: Test | Service
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from services.hf_model_manifest import Snapshot, SnapshotFile, SNAPSHOTS
from services.hf_snapshot_download import SnapshotError, stage_snapshot, download_file, SnapshotDownload, _redirect, local_snapshot_status
from services.model_provider_connections import ModelProviderConnections
from services.hf_snapshot_inspection import preview_snapshot_import
from tools.test_model_provider_connections import HUB, INFERENCE

DATA = b"verified fixture"
META = b'{"fixture":true}'
MODEL = Snapshot("fixture/public","a"*40,(
    SnapshotFile("model.safetensors",len(DATA),"sha256",hashlib.sha256(DATA).hexdigest()),
    SnapshotFile("config.json",len(META),"git-blob-sha1",hashlib.sha1(b"blob "+str(len(META)).encode()+b"\0"+META).hexdigest())
))

def transport(key,snapshot,item,write,cancel,deadline):
    write(DATA if item.name=="model.safetensors" else META)

class DownloadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"runtime"/"model-providers"/"huggingface"
        self.cancel=Event()
        self.space=lambda _:SimpleNamespace(free=10**10)

    def stage(self,**kwargs):
        return stage_snapshot(self.root,HUB,MODEL,self.cancel,Mock(),
            transport=kwargs.get("transport",transport),free_space=kwargs.get("free_space",self.space))

    def test_verified_bytes_and_existing_snapshot_untouched(self):
        first=self.stage()
        self.assertEqual((self.root/first/"model.safetensors").read_bytes(),DATA)
        self.assertEqual((self.root/first/"config.json").read_bytes(),META)
        self.assertTrue((self.root/first/"snapshot-verified.json").is_file())
        self.assertNotIn(HUB,(self.root/first/"snapshot-verified.json").read_text())
        second=self.stage(transport=Mock(side_effect=AssertionError("download not needed")))
        self.assertEqual(first,second)
        self.assertEqual((self.root/first/"model.safetensors").read_bytes(),DATA)

    def test_bad_digest_size_cancel_disk_no_partial_ready(self):
        for fun in (lambda *args:args[3](b"x"*len(DATA)),
                    lambda *args:args[3](b"x"*(len(DATA)+1)),
                    lambda *args:self.cancel.set()):
            self.cancel.clear()
            with self.assertRaises(SnapshotError):
                self.stage(transport=fun)
            self.assertEqual([p for p in self.root.iterdir() if p.name!="runtime.lock"],[])
        self.cancel.clear()
        with self.assertRaisesRegex(SnapshotError,"DISK_SPACE"):
            self.stage(free_space=lambda _:SimpleNamespace(free=1))
        self.assertEqual([p for p in self.root.iterdir() if p.name!="runtime.lock"],[])

    def test_resume_after_second_file_failure_no_redownload(self):
        def fail(key,snap,item,write,cancel,deadline):
            if item.name=="config.json":
                raise SnapshotError("NETWORK_FAILED")
            transport(key,snap,item,write,cancel,deadline)
        with self.assertRaisesRegex(SnapshotError,"NETWORK_FAILED"):
            self.stage(transport=fail)
        self.assertEqual(local_snapshot_status(self.root,MODEL),{"state":"partial_unverified","present_bytes":len(DATA)})
        again=Mock(side_effect=transport)
        result=self.stage(transport=again)
        self.assertEqual(again.call_count,1)
        self.assertEqual(again.call_args.args[2].name,"config.json")
        self.assertEqual((self.root/result/"model.safetensors").read_bytes(),DATA)
        self.assertEqual(local_snapshot_status(self.root,MODEL)["state"],"present_unverified")

    def test_tamper_existing_same_size_is_not_overwritten(self):
        directory=self.root/self.stage()
        path=directory/"model.safetensors"
        path.write_bytes(b"x"*len(DATA))
        transport_mock=Mock()
        with self.assertRaisesRegex(SnapshotError,"LOCAL_FILE_CHANGED"):
            self.stage(transport=transport_mock)
        transport_mock.assert_not_called()
        self.assertEqual(path.read_bytes(),b"x"*len(DATA))

    def test_compatibility_preview_reads_pinned_config_and_safetensors_only(self):
        header=json.dumps({"weight":{"dtype":"F32","shape":[1],"data_offsets":[0,4]}}).encode()
        weight=len(header).to_bytes(8,"little")+header+b"abcd"
        config=json.dumps({"architectures":["Qwen3ForCausalLM"],"model_type":"qwen3"}).encode()
        contents={"config.json":config,"model.safetensors":weight}
        snap=Snapshot(SNAPSHOTS[0].repo,MODEL.revision,tuple(
            SnapshotFile(name,len(data),"sha256",hashlib.sha256(data).hexdigest()) for name,data in contents.items()))
        result=stage_snapshot(self.root,HUB,snap,self.cancel,Mock(),free_space=self.space,
            transport=lambda key,snapshot,item,write,cancel,deadline:write(contents[item.name]))
        preview=preview_snapshot_import(self.root,snap,result)
        self.assertEqual(preview,{"state":"format_checked_engine_pending","purpose":"completion","architecture":"Qwen3ForCausalLM"})
        self.assertEqual(preview_snapshot_import(self.root,snap,"../other")["state"],"format_rejected")
        (self.root/result/"config.json").write_bytes(config.replace(b"qwen3",b"qwen2"))
        self.assertEqual(preview_snapshot_import(self.root,snap,result)["state"],"format_rejected")

    def test_symlink_root_rejected(self):
        self.root.parent.mkdir(parents=True)
        outside=self.root.parent.parent/"outside"
        outside.mkdir()
        try:
            self.root.symlink_to(outside,target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation not available")
        with self.assertRaises(Exception):
            self.stage()
        self.assertEqual(list(outside.iterdir()),[])

    @patch("services.hf_snapshot_download.http.client.HTTPSConnection")
    def test_cdn_redirect_no_auth_and_unknown_host_denied(self,connect):
        hub,cdn=Mock(),Mock()
        item=MODEL.files[0]
        response=hub.getresponse.return_value
        response.status=302
        meta={"X-Repo-Commit":MODEL.revision,"ETag":item.digest,
              "X-Linked-Size":str(item.bytes),"Location":"https://cas-bridge.xethub.hf.co/path?signature=secret"}
        response.getheader.side_effect=meta.get
        body=cdn.getresponse.return_value
        body.status=200
        body.getheader.side_effect={"Content-Length":str(item.bytes)}.get
        body.read1.side_effect=[DATA,b""]
        connect.side_effect=[hub,cdn]
        write=Mock()
        download_file(HUB,MODEL,item,write,self.cancel,float("inf"))
        self.assertEqual(hub.request.call_args.kwargs["headers"]["Authorization"],"Bearer "+HUB)
        self.assertNotIn("Authorization",cdn.request.call_args.kwargs["headers"])
        write.assert_called_once_with(DATA)
        self.assertEqual(_redirect("https://us.aws.cdn.hf.co/xet-bridge-us/fixture?Signature=fixture",MODEL,item),
                         ("us.aws.cdn.hf.co","/xet-bridge-us/fixture?Signature=fixture"))
        meta["Location"]="https://cas-bridge.xethub.hf.co.evil.invalid/path"
        connect.side_effect=[hub]
        with self.assertRaisesRegex(SnapshotError,"REDIRECT_DENIED"):
            download_file(HUB,MODEL,item,write,self.cancel,float("inf"))

    def test_exact_same_origin_git_cache_redirect(self):
        item=MODEL.files[1]
        cache=f"/api/resolve-cache/models/{MODEL.repo}/{MODEL.revision}/{item.name}"
        self.assertEqual(_redirect(cache,MODEL,item),("huggingface.co",cache))
        self.assertEqual(_redirect("https://huggingface.co"+cache,MODEL,item),("huggingface.co",cache))
        for bad in (cache+"?x=1","/api/whoami-v2","https://huggingface.co/other","//huggingface.co"+cache):
            with self.assertRaises(SnapshotError):
                _redirect(bad,MODEL,item)

    def test_separate_owner_auth_cancel_on_revoke(self):
        stage=Mock(side_effect=lambda root,key,snap,event,progress: event.wait(2))
        d=SnapshotDownload(self.root.parents[2],stage=stage)
        service=ModelProviderConnections(lambda key,**kw:"authorized" if kw else "verified",downloads=d)
        owner=object()
        model=SNAPSHOTS[0].repo
        fields={"provider":"hf-hub","confirm":True,"model":model}
        with self.assertRaises(PermissionError):
            service.download(owner,fields)
        service.configure(owner,{"provider":"hf-inference","api_key":INFERENCE,"confirm":True})
        service.check(owner,{"provider":"hf-inference","confirm":True})
        with self.assertRaises(PermissionError):
            service.download(owner,fields)
        service.configure(owner,{"provider":"hf-hub","api_key":HUB,"confirm":True})
        service.check(owner,{"provider":"hf-hub","confirm":True})
        service.access(owner,fields)
        service.download(owner,fields)
        with self.assertRaises(PermissionError):
            service.download(owner,fields)
        service.revoke()
        d._worker.join(3)
        self.assertFalse(d._worker.is_alive())
        self.assertTrue(d._cancel.is_set())
        self.assertEqual(stage.call_args.args[1],HUB)
        self.assertFalse(service.status(object())["connections"][0]["configured"])

if __name__=="__main__":
    unittest.main()
