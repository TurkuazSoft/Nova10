# Dosya Yolu: REPO_ROOT/tools/test_bilge_local_tasks.py
# Amac: Bilge ozel amacli local inference kontrat ve sinir testleri
# Modul - Python Test | Version: 0.1.0
from contextlib import contextmanager
import json
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch

from services.bilge_local_tasks import prompt_for,run_specialized,MAX_OUTPUT
from services.hf_model_manifest import SNAPSHOTS
from services.hf_snapshot_download import SnapshotError


class BilgeTasksTests(TestCase):
    def setUp(self):
        self.alias="nova10-bilge-9b-base:"+SNAPSHOTS[0].revision[:12]+"-"+"a"*16
        self.digest="b"*64;self.runtime=SimpleNamespace(models_dir="unused",require_ready=Mock())
        self.cancel=Event();self.connection=Mock();self.response=self.connection.getresponse.return_value
        self.response.status=200;self.result={"model":self.alias,"done":True,"response":"örnek","eval_count":1,"prompt_eval_count":5}
        self.response.read.side_effect=lambda n:json.dumps(self.result).encode()
        self.locked=False
        @contextmanager
        def custody(*args,**kw):
            self.locked=True
            try:yield {"alias":self.alias,"digest":self.digest}
            finally:self.locked=False
        @contextmanager
        def transport(*args,**kw):
            self.assertTrue(self.locked);yield self.connection
        p=patch("services.bilge_local_tasks.verified_specialized_model",side_effect=custody);self.verify=p.start();self.addCleanup(p.stop)
        for target,value in [("_local_models_root","unused"),("_engine_manifest",(SimpleNamespace(digest=self.digest,source_manifest_digest=None),b"manifest")),("_inventory_digest",self.digest)]:
            p=patch("services.bilge_local_tasks."+target,return_value=value);m=p.start();self.addCleanup(p.stop)
            if target=="_inventory_digest":self.inventory=m
        p=patch("services.bilge_local_tasks._connection",side_effect=transport);p.start();self.addCleanup(p.stop)
    def run_task(self,**kw):return run_specialized("unused",SNAPSHOTS[0],self.runtime,None,self.cancel,Mock(),**kw)
    def test_raw_completion_exact_payload(self):
        result=self.run_task(text="Merhaba",tokens=1)
        self.assertEqual(result["text"],"örnek");self.assertFalse(self.locked)
        args,kw=self.connection.request.call_args;self.assertEqual(args,("POST","/api/generate"))
        self.assertEqual(json.loads(kw["body"]),{"model":self.alias,"prompt":"Merhaba","raw":True,"stream":False,
            "options":{"num_predict":1,"num_ctx":4096,"temperature":0},"keep_alive":0})
    def test_translation_format_both_directions(self):
        for target in ("Turkish","English"):
            self.assertEqual(prompt_for("translation","Hello.",target),"<start_of_turn>user\nYou are a helpful assistant.\n\n"
                f"Translate the following segment into {target}, without additional explanation.\n\nHello.<end_of_turn>\n<start_of_turn>model\n")
    def test_invalid_fields_refused_before_verification(self):
        for fields in ({"text":""},{"text":"é"*1025},{"text":"<|im_start|>"},{"text":"<start_of_turn>"},
                       {"text":"<bos>"},{"text":"x\x00"},{"text":"x","tokens":True},{"text":"x","tokens":257},
                       {"text":"x","language":"Turkish"}):
            with self.assertRaises(ValueError):self.run_task(**fields)
        self.verify.assert_not_called()
        with self.assertRaises(ValueError):prompt_for("translation","x","French")
    def test_result_untrusted_and_bounded(self):
        for bad in ({"done":False},{"model":"different"},{"eval_count":2},{"eval_count":True},{"prompt_eval_count":0},{"error":"secret"}):
            original=self.result.copy();self.result.update(bad)
            with self.assertRaisesRegex(SnapshotError,"BILGE_RESPONSE_INVALID"):self.run_task(text="Hi",tokens=1)
            self.result=original
        self.response.read.side_effect=None;self.response.read.return_value=b"x"*(MAX_OUTPUT+1)
        with self.assertRaisesRegex(SnapshotError,"BILGE_RESPONSE_LIMIT"):self.run_task(text="Hi",tokens=1)
    def test_inventory_change_and_cancel_never_return_result(self):
        self.inventory.side_effect=[self.digest,"c"*64]
        with self.assertRaisesRegex(SnapshotError,"BILGE_MANIFEST_MISMATCH"):self.run_task(text="Hi",tokens=1)
        self.inventory.side_effect=None;self.inventory.return_value=self.digest;self.cancel.set()
        with self.assertRaisesRegex(SnapshotError,"CANCELLED"):self.run_task(text="Hi",tokens=1)

    def test_native_reference_loads_isolated_portable_deps_and_exact_template(self):
        # Reproduce the failed native harness launch without needing weights.
        import subprocess,sys,tempfile
        from pathlib import Path
        from tools.verify_hf_ollama_import import _template_reference_arguments
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);deps=root/"deps";deps.mkdir();model=root/"model";model.mkdir()
            (model/"chat_template.jinja").write_text("pinned-fixture",encoding="utf-8")
            (deps/"transformers.py").write_text('''class AutoTokenizer:
    bos_token="<bos>"
    @classmethod
    def from_pretrained(cls, path, *, local_files_only, trust_remote_code):
        assert local_files_only and not trust_remote_code
        return cls()
    def apply_chat_template(self, messages, *, chat_template, tokenize, add_generation_prompt):
        assert chat_template=="pinned-fixture" and add_generation_prompt
        assert messages[0]=={"role":"system","content":"You are a helpful assistant."}
        assert messages[1]["content"].endswith("\\n\\nHello.")
        return [1,2,3] if tokenize else "<bos>"+messages[1]["content"]
''',encoding="utf-8")
            for language in ("Turkish","English"):
                args=_template_reference_arguments(root,model,language)
                self.assertEqual(args[1:4],["-I","-B","-c"])
                run=subprocess.run([sys.executable,*args[1:]],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
                self.assertEqual(run.returncode,0)
                result=json.loads(run.stdout)
                self.assertEqual(result["count"],3)
                self.assertEqual(result["bos"],"<bos>")
                self.assertIn("into "+language,result["prompt"])
            with self.assertRaises(ValueError):_template_reference_arguments(root,model,"French")
