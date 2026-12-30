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
        names=[*ROOT_FILES,"config/bootstrap.yml","tools/runtime_composition_root.py",
               "tools/test_example.py","tools/verify_example.py","tools/pdf_qa/pdf_text_worker.py","tools/build_pdf_runtime.py","data/real.db",".env","private/key.pem"]
        copied=stage_source([("100644",n) for n in names],lambda n:n.encode(),stage)
        self.assertIn("tools/runtime_composition_root.py",copied)
        self.assertTrue((stage/"app/tools/runtime_composition_root.py").is_file())
        self.assertFalse((stage/"tools").exists())
        for name in ("tools/test_example.py","tools/verify_example.py","tools/pdf_qa/pdf_text_worker.py","tools/build_pdf_runtime.py","data/real.db",".env","private/key.pem"):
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
