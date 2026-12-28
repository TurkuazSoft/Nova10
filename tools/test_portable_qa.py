# Dosya Yolu: REPO_ROOT/tools/test_portable_qa.py
# Amac: QA cift tiklama baslangici ve yetki yalitimi
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Islem state ve yerel tarayici negatif testleri
# Bagimli Oldugu Katman: Test

from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import Mock
from tools.portable_qa import configure_portable_environment, open_local_browser


class PortableQATests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.app = self.root / "app"
        self.app.mkdir()
        self.local = self.root / "Local"
        self.local.mkdir()
        self.marker = self.app / "package-manifest.json"
        self.marker.write_text(json.dumps({"kind":"windows-x64-portable-qa", "qa_only":True}))

    def test_isolated_persistent_state_and_no_inherited_grants(self):
        env = {"LOCALAPPDATA":str(self.local), "NOVA10_WEBUI_CHAT_FIXTURE":"1",
               "NOVA10_WEBUI_OLLAMA_MODEL":"example", "NOVA10_WEBUI_MEMORY_STORAGE":"1",
               "NOVA10_WEBUI_MEMORY_GRANT":"enroll", "NOVA10_NATIVE_WORKER_HOST":"example"}
        initial = dict(env)
        first = configure_portable_environment(env, app_root=self.app)
        second = configure_portable_environment(initial, app_root=self.app)
        self.assertEqual(first, self.local / "Nova10-QA")
        self.assertEqual(first, second)
        self.assertEqual(env, {"LOCALAPPDATA":str(first), "NOVA10_WEBUI_ENABLED":"1"})
        self.assertFalse((self.local / "Nova10").exists())
        self.assertFalse(first.exists())

    def test_missing_or_nonqa_manifest_denies(self):
        self.marker.unlink()
        for marker in (None, {"kind":"windows-x64-portable-qa", "qa_only":False}):
            if marker is not None:
                self.marker.write_text(json.dumps(marker))
            with self.assertRaises(ValueError):
                configure_portable_environment({"LOCALAPPDATA":str(self.local)}, app_root=self.app)

    def test_missing_relative_or_file_state_denies(self):
        for env in ({}, {"LOCALAPPDATA":"relative"}, {"LOCALAPPDATA":str(self.marker)}):
            with self.assertRaises(ValueError):
                configure_portable_environment(env, app_root=self.app)
        (self.local / "Nova10-QA").write_text("not a directory")
        with self.assertRaises(ValueError):
            configure_portable_environment({"LOCALAPPDATA":str(self.local)}, app_root=self.app)

    def test_browser_only_exact_loopback(self):
        start = Mock()
        self.assertTrue(open_local_browser("http://127.0.0.1:8766/", opener=start))
        start.assert_called_once_with("http://127.0.0.1:8766/")
        for url in ("https://127.0.0.1:8766/", "http://example.org:8766/",
                    "http://127.0.0.1:8766/?code=secret","http://127.0.0.1:8766/#code",
                    "http://u:p@127.0.0.1:8766/", "http://127.0.0.1:8766/api",
                    "http://127.0.0.1:99999/", "file:///C:/Windows"):
            self.assertFalse(open_local_browser(url, opener=start))
        start.assert_called_once()

    def test_browser_failure_is_nonfatal(self):
        self.assertFalse(open_local_browser("http://127.0.0.1:8766/",
                                           opener=Mock(side_effect=OSError)))


if __name__ == "__main__":
    unittest.main()
