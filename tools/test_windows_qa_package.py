# Dosya Yolu: REPO_ROOT/tools/test_windows_qa_package.py
# Amac: Windows QA paket aracinin negatif / metadata regresyonu
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Yalitilmis olgular; gercek Windows build/runtime kaniti degil
# Bagimli Oldugu Katman: Test | Tool

from pathlib import Path
import tempfile
import unittest
import zipfile
import stat
import json

from tools.windows_qa_package import (clean_relative, extract_verified_zip, pinned_inputs,
    sha_inventory, zip_package, verify_extracted, digest, stage_source, ROOT_FILES,
    pe_imports, PackageError, NODE, PYTHON, coding_owner_receipt)

ROOT=Path(__file__).resolve().parents[1]


class WindowsQAPackageTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()

    def archive(self,entries):
        path=self.root/"fixture.zip"
        with zipfile.ZipFile(path,"w") as z:
            for entry,body in entries:z.writestr(entry,body)
        return path

    def test_variant_failure_uses_only_fixed_error_code(self):
        from tools.verify_windows_console_session import variant_model_failure
        self.assertEqual(variant_model_failure({"status":"failed","error":"MODEL_NO_FINAL_ANSWER"}),
                         "QA_DESKTOP_VARIANT_MODEL_FAILED_MODEL_NO_FINAL_ANSWER")
        self.assertEqual(variant_model_failure({"status":"failed","error":"private customer text"}),
                         "QA_DESKTOP_VARIANT_MODEL_FAILED_UNKNOWN")

    def test_failure_location_does_not_expose_exception_text_or_paths(self):
        from tools.windows_qa_package import sanitized_failure_location
        namespace={}
        exec(compile("def probe():\n    raise OSError(10060, 'secret /private/location')",
                     "/private/verify_windows_console_session.py","exec"),namespace)
        try:
            namespace["probe"]()
        except OSError as exc:
            result=sanitized_failure_location(exc)
        self.assertEqual(result,{"frames":[{"file":"verify_windows_console_session.py","line":2}],"errno":10060})
        self.assertNotIn("private",json.dumps(result))

    def test_variant_qa_http_phase_budget_and_single_mutation(self):
        from tools.verify_windows_console_session import variant_qa_request, VARIANT_QA_BUDGETS
        from unittest.mock import Mock
        import http.client
        for phase,budget in VARIANT_QA_BUDGETS.items():
            for exc,suffix in ((TimeoutError("private"),"HTTP_TIMEOUT"),
                               (OSError("private"),"HTTP_TRANSPORT"),
                               (http.client.RemoteDisconnected("private"),"HTTP_TRANSPORT"),
                               (RuntimeError("private"),"HTTP_STATUS")):
                fake=Mock(side_effect=exc)
                with self.assertRaisesRegex(RuntimeError,"^QA_DESKTOP_VARIANT_"+phase+"_"+suffix+"$"):
                    variant_qa_request(fake,phase,"POST","/fixture",202,{}, {})
                fake.assert_called_once_with("POST","/fixture",202,{}, {},timeout=budget)
        fake=Mock()
        with self.assertRaisesRegex(ValueError,"^QA_DESKTOP_VARIANT_PHASE$"):
            variant_qa_request(fake,"unexpected","POST","/fixture",202)
        fake.assert_not_called()
        self.assertEqual(VARIANT_QA_BUDGETS["CHAT_ADMIT"],20)
        self.assertEqual(VARIANT_QA_BUDGETS["CHAT_STATUS"],10)

    def test_variant_qa_actual_slow_loopback_response(self):
        # Deterministic narrowly owned HTTP fixture. The old default four
        # seconds is too short when the runner's local HTTP reply takes 4.2s.
        # Use two independent read transactions, never retry a mutation.
        import http.client
        import threading
        import time
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from unittest.mock import patch
        from tools.verify_windows_portable_desktop import request
        from tools.verify_windows_console_session import variant_qa_request
        calls=[]
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                calls.append(self.path)
                time.sleep(4.2)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type","application/json")
                    self.end_headers()
                    self.wfile.write(b'{"ok":true}')
                except OSError:
                    pass
            def log_message(self,*args):
                pass
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        native=http.client.HTTPConnection
        def owned_connection(host,port,timeout):
            self.assertEqual(host,"127.0.0.1")
            return native("127.0.0.1",server.server_port,timeout=timeout)
        try:
            with patch("tools.verify_windows_portable_desktop.http.client.HTTPConnection",side_effect=owned_connection):
                with self.assertRaises(TimeoutError):
                    request("GET","/old",200)
                result,_=variant_qa_request(request,"HISTORY","GET","/separate",200)
                self.assertEqual(result,{"ok":True})
            self.assertEqual(calls,["/old","/separate"])
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=2)

    def test_reason_pull_qa_deadlines_no_mutation_retry(self):
        from tools.verify_windows_console_session import begin_reason_pull, reason_pull_status
        from unittest.mock import Mock
        fake = Mock(side_effect=TimeoutError)
        with self.assertRaisesRegex(RuntimeError, "QA_DESKTOP_REASON_PULL_ADMISSION_HTTP_TIMEOUT"):
            begin_reason_pull(fake, "qwen3:1.7b", {})
        fake.assert_called_once_with("POST", "/api/models/pulls", 202,
                                     {"model": "qwen3:1.7b", "confirm": True}, {}, timeout=20)
        fake.reset_mock()
        with self.assertRaisesRegex(RuntimeError, "QA_DESKTOP_REASON_PULL_STATUS_HTTP_TIMEOUT"):
            reason_pull_status(fake, "fixture", {})
        fake.assert_called_once_with("GET", "/api/models/pulls/fixture", 200, headers={}, timeout=10)
        fake = Mock(return_value=({"status": "completed", "completed_bytes": 10}, None))
        self.assertEqual(reason_pull_status(fake, "fixture", {})["completed_bytes"], 10)

    def test_reason_followup_qa_budgets_and_sanitized_timeout(self):
        from tools.verify_windows_console_session import reason_qa_request, REASON_QA_BUDGETS
        from unittest.mock import Mock
        for phase,budget in REASON_QA_BUDGETS.items():
            fake=Mock(side_effect=TimeoutError("private fixture detail"))
            with self.assertRaisesRegex(RuntimeError, "^QA_DESKTOP_REASON_"+phase+"_HTTP_TIMEOUT$"):
                reason_qa_request(fake,phase,"POST","/fixture",202,{}, {})
            fake.assert_called_once_with("POST","/fixture",202,{}, {},timeout=budget)
        fake=Mock()
        with self.assertRaisesRegex(ValueError,"PHASE"):
            reason_qa_request(fake,"unexpected","POST","/fixture",202)
        fake.assert_not_called()
        self.assertGreaterEqual(REASON_QA_BUDGETS["ACTIVATE"], 5*3)

    def test_knowledge_fixture_preflight_and_phase_labels(self):
        from tools.verify_pdf_text_qa import pdf_fixture,knowledge_model_fixture,KNOWLEDGE_MODEL_FIXTURE_SHA
        import hashlib
        # Reproduce exact first failure before native ingestion or model.
        with self.assertRaisesRegex(RuntimeError,"^PDF_QA_FIXTURE_TEXT$"):
            pdf_fixture(["OEM 9807289880 codeword is LANTERN."])
        fixture=knowledge_model_fixture()
        self.assertIn(b"OEM 9807289880 CODEWORD IS LANTERN",fixture)
        self.assertEqual(hashlib.sha256(fixture).hexdigest(),KNOWLEDGE_MODEL_FIXTURE_SHA)
        self.assertEqual(len(fixture),615)
        from tools.verify_windows_console_session import knowledge_qa_request,KNOWLEDGE_QA_BUDGETS,knowledge_ingest_payload
        import base64
        # Exact second failure: skills/model catalog dict clobbered PDF bytes.
        model_catalog={"models":[]}
        with self.assertRaisesRegex(RuntimeError,"^QA_DESKTOP_KNOWLEDGE_FIXTURE_INVALID$"):
            knowledge_ingest_payload(model_catalog,"fixture")
        with self.assertRaisesRegex(RuntimeError,"^QA_DESKTOP_KNOWLEDGE_FIXTURE_INVALID$"):
            knowledge_ingest_payload(fixture+b"x","fixture")
        payload=knowledge_ingest_payload(fixture,"fixture")
        self.assertEqual(payload["source_sha256"],KNOWLEDGE_MODEL_FIXTURE_SHA)
        self.assertEqual(base64.b64decode(payload["data_base64"],validate=True),fixture)
        self.assertIs(payload["confirm"],True)
        from unittest.mock import Mock
        for phase,timeout in KNOWLEDGE_QA_BUDGETS.items():
            for exc,suffix in ((TimeoutError("private fixture detail"),"HTTP_TIMEOUT"),
                               (RuntimeError("private fixture detail"),"HTTP_STATUS")):
                fake=Mock(side_effect=exc)
                with self.assertRaisesRegex(RuntimeError,"^QA_DESKTOP_KNOWLEDGE_"+phase+"_"+suffix+"$"):
                    knowledge_qa_request(fake,phase,"POST","/fixture",202,{}, {})
                fake.assert_called_once_with("POST","/fixture",202,{}, {},timeout=timeout)

    def test_cutoff_qa_requires_real_length_and_exact_receipts(self):
        from unittest.mock import Mock
        from tools.verify_windows_console_session import verify_ask_length_completion,ASK_CUTOFF_QA_PROMPTS

        def exercise(statuses, corrupt=False):
            conversations={}
            jobs={}
            sent=[]
            def request(method,path,status,body=None,headers=None,*,timeout=4):
                if path=="/api/conversations":
                    cid=str(len(conversations)+1)
                    conversations[cid]=[]
                    return {"conversation":{"id":cid}},None
                if method=="POST" and path=="/api/chat":
                    rid=body["request_id"]
                    self.assertNotIn(rid,jobs)
                    self.assertEqual(body["generation_options"],{"temperature":0,"num_predict":128})
                    question=body["messages"][0]["content"]
                    self.assertEqual(question,ASK_CUTOFF_QA_PROMPTS[len(sent)])
                    sent.append(body)
                    answer={"status":"completed","provider":"ollama-local","answer":"synthetic product receipt"}
                    assistant={"role":"assistant","content":answer["answer"]}
                    completion=statuses[len(sent)-1]
                    if completion:
                        answer["completion_status"]=completion
                        assistant["completion_status"]=completion
                    conversations[body["conversation_id"]]=[{"role":"user","content":question},assistant]
                    jobs[rid]=answer
                    return {},None
                if path.startswith("/api/chat/"):
                    return jobs[path.rsplit("/",1)[-1]],None
                cid=path.split("/")[3]
                messages=conversations[cid]
                if path.endswith("/export"):
                    return {"export":{"messages":[] if corrupt else messages}},None
                return {"messages":messages},None
            return request,sent

        request,sent=exercise([None,"length"])
        diagnose=Mock(return_value={"reason":"stop","eval_count":42})
        receipt=verify_ask_length_completion(request,"smollm2:135m",{},diagnostic=diagnose)
        self.assertEqual(receipt,{"actual_provider_cutoff":"PASS","exact_history_export":"PASS"})
        self.assertEqual(len(sent),2)
        diagnose.assert_called_once_with("smollm2:135m",ASK_CUTOFF_QA_PROMPTS[0])
        request,sent=exercise([None,None,None])
        with self.assertRaisesRegex(RuntimeError,"^QA_DESKTOP_COMPLETION_LENGTH_NOT_OBSERVED$"):
            verify_ask_length_completion(request,"smollm2:135m",{})
        self.assertEqual(len(sent),3)
        request,sent=exercise(["length"],corrupt=True)
        with self.assertRaisesRegex(RuntimeError,"^QA_DESKTOP_COMPLETION_PERSIST$"):
            verify_ask_length_completion(request,"smollm2:135m",{})
        self.assertEqual(len(sent),1)

    def test_native_qa_marker_prerequisite_before_build(self):
        from tools.windows_qa_package import validate_native_qa_prerequisites
        # Exact failing candidate selected the PDF host without the marker
        # that retrieves the approved WASI guest and notice archive.
        with self.assertRaisesRegex(PackageError,"^QA_PDF_HOST_NOTICE_MARKER_REQUIRED$"):
            validate_native_qa_prerequisites(b"fix(knowledge) [pdf-app-qa]",None,None)
        with self.assertRaisesRegex(PackageError,"^QA_PDF_HOST_NOTICE_PREREQUISITE$"):
            validate_native_qa_prerequisites(b"[pdf-app-qa] [coding-portable-package-qa]",object(),None)
        with self.assertRaisesRegex(PackageError,"^QA_PORTABLE_CONVERTER_GGUF_MARKER_REQUIRED$"):
            validate_native_qa_prerequisites(b"[hf-portable-converter-qa]",None,None)
        validate_native_qa_prerequisites(b"plain development candidate",None,None)
        validate_native_qa_prerequisites(
            b"[hf-gguf-qa] [hf-portable-converter-qa] [coding-portable-package-qa] [pdf-app-qa]",object(),object())

    def test_ocr_package_requires_exact_explicit_candidate(self):
        from tools.windows_qa_package import validate_native_qa_prerequisites
        marker=b"[coding-portable-package-qa] [pdf-app-qa] [ocr-candidate-qa] [ocr-packaged-app-qa]"
        with self.assertRaisesRegex(PackageError,"^QA_OCR_PACKAGE_EXPLICIT_INPUT$"):
            validate_native_qa_prerequisites(marker,object(),object())
        with self.assertRaisesRegex(PackageError,"^QA_OCR_PACKAGE_EXPLICIT_INPUT$"):
            validate_native_qa_prerequisites(b"plain",None,None,object())
        with self.assertRaisesRegex(PackageError,"^QA_OCR_PACKAGE_MARKERS$"):
            validate_native_qa_prerequisites(b"[ocr-packaged-app-qa]",None,None,object())
        validate_native_qa_prerequisites(marker,object(),object(),object())

    def test_ocr_package_stage_refuses_existing_runtime_and_changed_archive(self):
        from tools.windows_qa_package import stage_packaged_ocr
        stage=self.root/"package";stage.mkdir()
        runtime=stage/"runtime";runtime.mkdir()
        exe=stage/"nova10.exe";exe.write_bytes(b"fixture")
        artifact=self.root/"ocr.zip";artifact.write_bytes(b"changed")
        scratch=self.root/"staging"
        (runtime/"pdf").mkdir()
        (runtime/"pdf"/"existing").write_bytes(b"preserve")
        target=runtime/"ocr";target.mkdir()
        (target/"existing").write_bytes(b"preserve too")
        with self.assertRaisesRegex(PackageError,"^QA_OCR_PACKAGE_FRESH_STAGE$"):
            stage_packaged_ocr(artifact,exe,stage,scratch)
        self.assertEqual((target/"existing").read_bytes(),b"preserve too")
        (target/"existing").unlink();target.rmdir()
        with self.assertRaisesRegex(PackageError,"^QA_OCR_PACKAGE_ARTIFACT_PIN$"):
            stage_packaged_ocr(artifact,exe,stage,scratch)
        self.assertFalse(scratch.exists())
        self.assertFalse(target.exists())
        self.assertEqual((runtime/"pdf"/"existing").read_bytes(),b"preserve")

    def test_pdf_model_scenario_isolated_from_workspace_file_fixture(self):
        import ast
        import base64
        import inspect
        from unittest.mock import Mock
        from tools.verify_pdf_text_qa import knowledge_model_fixture,KNOWLEDGE_MODEL_FIXTURE_SHA
        from tools.verify_windows_console_session import verify_native_desktop,verify_selected_pdf_model_context
        # Previous real native test evaluated its reopened-file comparison
        # against the PDF POST dict, not the independently persisted bytes.
        original=b"workspace fixture"
        self.assertNotEqual(original,{"source_sha256":KNOWLEDGE_MODEL_FIXTURE_SHA})
        function=ast.parse(inspect.getsource(verify_native_desktop))
        file_writes=[n for n in ast.walk(function) if isinstance(n,ast.Name)
                     and n.id=="workspace_file_bytes" and isinstance(n.ctx,ast.Store)]
        self.assertEqual(len(file_writes),1)
        self.assertFalse(any(isinstance(n,ast.Name) and n.id=="payload" and isinstance(n.ctx,ast.Store)
                             for n in ast.walk(function)))
        self.assertIn("reopened.read_file(project,file_id)==(resource,workspace_file_bytes)",inspect.getsource(verify_native_desktop))
        # Exercise the exact factored orchestration without pretending a
        # mocked reply is actual Windows/model acceptance.
        fixture=knowledge_model_fixture()
        hit={"sha256":KNOWLEDGE_MODEL_FIXTURE_SHA,"page":1,"offset":4,
             "original_page_sha":"1"*64,"text_sha":"2"*64,"revision":0}
        from services.knowledge_chat_context import present_citation
        collection="a"*32
        answer="LANTERN"
        citation=present_citation({"schema":"nova10.knowledge-citation.v1",
                                   "collection":collection,"query":"9807289880","ref":hit})
        question="What is the codeword in the selected OEM reference? Reply with just the codeword."
        request=Mock(side_effect=[(row,None) for row in (
            {"collection":{"id":collection}},{},{"job":{"phase":"completed"}},
            {"grant":{"epoch":"epoch"}},{"matches":[hit]},{"conversation":{"id":"conversation"}},
            {},{},{"status":"completed","provider":"ollama-local","answer":answer,"knowledge_citation":citation},
            {"messages":[{"content":question},{"content":answer,"knowledge_citation":citation}]},{},{})])
        def require(ok,code):
            if not ok:raise RuntimeError(code)
        result=verify_selected_pdf_model_context(request,require,headers={},
            status={"permissions":["knowledge.manage","knowledge.lookup"]},
            knowledge_pdf_bytes=fixture,model_id="qa-model")
        self.assertEqual(result,{"actual_model_response":"PASS","native_pdf":"PASS",
            "exact_question":"PASS","server_citation":"PASS","stale_denied":"PASS","revoked_denied":"PASS"})
        calls=request.call_args_list
        self.assertEqual([c.args[2] for c in calls],[201,202,200,200,200,201,400,202,200,200,200,403])
        self.assertEqual(base64.b64decode(calls[1].args[3]["data_base64"]),fixture)
        self.assertEqual(calls[6].args[3]["knowledge_selection"]["ref"]["text_sha"],"0"*64)
        self.assertEqual(calls[7].args[3]["knowledge_selection"]["ref"],hit)
        self.assertEqual(calls[7].args[3]["messages"],[{"role":"user","content":question}])
        self.assertNotEqual(calls[7].args[3]["request_id"],calls[11].args[3]["request_id"])

    def test_bad_windows_paths(self):
        for path in ("../evil","a/../evil","/abs","C:/abs","a\\b","a//b","CON.txt",
                     "dir/NUL","trail. ","a:stream","a/./b"):
            with self.subTest(path=path),self.assertRaisesRegex(PackageError,"PATH_INVALID"):
                clean_relative(path)
        self.assertEqual(clean_relative("dir/file.txt").as_posix(),"dir/file.txt")

    def test_traversal_archive_rejected(self):
        path=self.archive([("../fixture.txt",b"fixture")])
        with self.assertRaisesRegex(PackageError,"PATH_INVALID"):
            extract_verified_zip(path,self.root/"out")
        self.assertFalse((self.root/"fixture.txt").exists())

    def test_case_collision_rejected(self):
        path=self.archive([("Dir/a.txt",b"fixture"),("dir/b.txt",b"fixture")])
        with self.assertRaisesRegex(PackageError,"CASE_COLLISION"):
            extract_verified_zip(path,self.root/"out")

    def test_symlink_rejected(self):
        link=zipfile.ZipInfo("link")
        link.create_system=3
        link.external_attr=(stat.S_IFLNK|0o777)<<16
        path=self.archive([(link,b"../outside")])
        with self.assertRaisesRegex(PackageError,"SPECIAL_FILE"):
            extract_verified_zip(path,self.root/"out")

    def test_wheel_pth_rejected(self):
        path=self.archive([("bad.pth",b"import fixture")])
        with self.assertRaisesRegex(PackageError,"WHEEL_UNSUPPORTED_LAYOUT"):
            extract_verified_zip(path,self.root/"out",wheel=True)

    def test_manifest_round_trip_and_changed_file_rejection(self):
        stage=self.root/"stage";stage.mkdir()
        (stage/"fixture.py").write_text("fixture")
        manifest=stage/"package-manifest.json"
        manifest.write_text(json.dumps({"files":sha_inventory(stage)}))
        expected=digest(manifest)
        archive=self.root/"package.zip"
        zip_package(stage,archive)
        extract_verified_zip(archive,self.root/"extracted")
        verify_extracted(self.root/"extracted",expected)
        (self.root/"extracted/fixture.py").write_text("changed")
        with self.assertRaisesRegex(PackageError,"FILE_MISMATCH"):
            verify_extracted(self.root/"extracted",expected)
        with self.assertRaisesRegex(PackageError,"OUTPUT_EXISTS"):
            zip_package(stage,archive)

    def test_runtime_source_allowlist(self):
        stage=self.root/"stage";stage.mkdir()
        names=[*ROOT_FILES,"config/bootstrap.yml","tools/runtime_composition_root.py","services/ocr_preview_contract.py","services/ocr_native_bridge.py","services/ocr_raster_native_bridge.py",
               "tools/test_example.py","tools/verify_example.py","tools/pdf_qa/pdf_text_worker.py","tools/build_pdf_runtime.py","tools/ocr-qa/vcpkg.json","tools/ocr-qa/synthetic-tr-en.pdf","tools/verify_ocr_windows_candidate.py","tools/verify_postgresql_ocr_preview.py","tools/verify_ocr_bridge_qa.py","tools/searxng-qa/windows-inputs.json","tools/searxng-qa/windows-version-frozen.py","tools/searxng_fixed_daemon_guest.py","tools/verify_searxng_windows_inputs.py","tools/searxng-qa/windows_eventloop_guest.py","tools/verify_searxng_windows_probe.py","tools/verify_searxng_windows_exemption.py","tools/ocr-qa/selected_raster_guest.py","tools/verify_ocr_selected_raster_linux_qa.py","tools/verify_ocr_selected_raster_windows.py","tools/ocr-qa/synthetic-selected-pages.pdf","data/real.db",".env","private/key.pem"]
        copied=stage_source([("100644",n) for n in names],lambda n:n.encode(),stage)
        self.assertIn("tools/runtime_composition_root.py",copied)
        self.assertIn("services/ocr_preview_contract.py",copied)
        self.assertIn("services/ocr_native_bridge.py",copied)
        self.assertIn("services/ocr_raster_native_bridge.py",copied)
        self.assertTrue((stage/"app/tools/runtime_composition_root.py").is_file())
        self.assertFalse((stage/"tools").exists())
        for name in ("tools/test_example.py","tools/verify_example.py","tools/pdf_qa/pdf_text_worker.py","tools/build_pdf_runtime.py","tools/ocr-qa/vcpkg.json","tools/ocr-qa/synthetic-tr-en.pdf","tools/verify_ocr_windows_candidate.py","tools/verify_postgresql_ocr_preview.py","tools/verify_ocr_bridge_qa.py","tools/searxng-qa/windows-inputs.json","tools/searxng-qa/windows-version-frozen.py","tools/searxng_fixed_daemon_guest.py","tools/verify_searxng_windows_inputs.py","tools/searxng-qa/windows_eventloop_guest.py","tools/verify_searxng_windows_probe.py","tools/verify_searxng_windows_exemption.py","tools/ocr-qa/selected_raster_guest.py","tools/verify_ocr_selected_raster_linux_qa.py","tools/verify_ocr_selected_raster_windows.py","tools/ocr-qa/synthetic-selected-pages.pdf","data/real.db",".env","private/key.pem"):
            self.assertNotIn(name,copied)

    def test_pe_non_windows_binary_rejected(self):
        p=self.root/"fake.exe";p.write_bytes(b"not-a-PE")
        with self.assertRaisesRegex(PackageError,"PE_INVALID"):
            pe_imports(p)

    def test_real_coding_receipt_windows_newlines(self):
        proof={"execution":"real-native","source_unchanged":True,"replay":"refused"}
        row=b"NOVA10_OWNER_BRIDGE_HTTP_PASS "+json.dumps(proof).encode()
        self.assertEqual(coding_owner_receipt(row+b"\r\n"),proof)
        self.assertEqual(coding_owner_receipt(row+b"\n"),proof)
        with self.assertRaisesRegex(PackageError,"QA_CODING_OWNER_RECEIPT"):
            coding_owner_receipt(row+b"\r\n"+row+b"\r\n")
        with self.assertRaisesRegex(PackageError,"QA_CODING_OWNER_ACCEPTANCE"):
            coding_owner_receipt(row.replace(b"real-native",b"synthetic")+b"\r\n")

    def test_published_input_lock_and_workflow_scope(self):
        inputs=pinned_inputs(ROOT/"scripts/windows-qa-inputs.json")
        self.assertEqual(inputs["cpython"]["version"],PYTHON)
        self.assertEqual(inputs["node-build"]["version"],NODE)
        self.assertEqual(len(inputs),11)
        self.assertEqual({k:inputs[k]["version"] for k in ("cryptography","cffi","pycparser")},
                         {"cryptography":"51.0.1","cffi":"2.1.1","pycparser":"3.12"})
        self.assertEqual(inputs["tzdata"]["version"],"2026.6")
        workflow=(ROOT/".github/workflows/ci.yml").read_text()
        self.assertIn("windows-portable-qa:",workflow)
        self.assertIn("github.event.pull_request.head.repo.full_name == github.repository",workflow)
        self.assertIn("ref: ${{ github.event.pull_request.head.sha || github.sha }}",workflow)
        self.assertIn("if-no-files-found: error",workflow)
        self.assertNotIn("pull_request_target:",workflow)
        self.assertNotIn("contents: write",workflow)


if __name__=="__main__":
    unittest.main()
