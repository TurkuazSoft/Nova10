# Dosya Yolu: REPO_ROOT/tools/test_project_memory_storage.py
# Amac: Runtime hafiza repository opt-in ve restart testleri
# Test - Python
# Version: 0.1.1
# Aciklama: Gercek SQLite, gecici OS data root, model veya canli veri yok
# Bagimli Oldugu Katman: Tool | Repository | Test

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from services.project_memory import Evidence, Kind, MemoryDraft, ProjectMemory
from tools.project_memory_storage import initialize_project_memory, MEMORY_DIRECTORY, MEMORY_DATABASE


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'OS data kökü' / 'Nova10'
        self.config = str(Path(tmp.name).resolve() / 'app' / 'config')
        for target, result in [('default_data_root', self.root),
                               ('default_config_directory', self.config)]:
            mock = patch('tools.application_paths.' + target, return_value=result)
            mock.start()
            self.addCleanup(mock.stop)

    def test_disabled_never_resolves_or_creates_data_root(self):
        with patch('tools.application_paths.default_data_root', side_effect=AssertionError):
            self.assertIsNone(initialize_project_memory('external', enabled=False))
        self.assertFalse(self.root.exists())
        with self.assertRaises(ValueError):
            initialize_project_memory(self.config, enabled='true')

    def test_reopen_preserves_record_and_isolates_projects(self):
        first = initialize_project_memory(self.config, enabled=True)
        memory = ProjectMemory(first, 'project-one')
        row = memory.remember(MemoryDraft(Kind.DECISION, 'Sentetik karar', 'fixture',
                                         Evidence.USER_APPROVED))
        del first, memory
        reopened = initialize_project_memory(self.config, enabled=True)
        self.assertEqual(ProjectMemory(reopened, 'project-one').recall(row.record_id), row)
        self.assertIsNone(ProjectMemory(reopened, 'project-two').recall(row.record_id))

    def test_new_process_reads_persisted_memory(self):
        repo = initialize_project_memory(self.config, enabled=True)
        row = ProjectMemory(repo, 'project-one').remember(
            MemoryDraft(Kind.DECISION, 'Restart fixture', 'fixture', Evidence.USER_APPROVED))
        program = (
            "import sys; from pathlib import Path; "
            "from repositories.sqlite_project_memory import SQLiteProjectMemory; "
            "from services.project_memory import ProjectMemory; "
            "repo=SQLiteProjectMemory(Path(sys.argv[1])); "
            "repo.initialize(); "
            "row=ProjectMemory(repo,'project-one').recall(sys.argv[2]); "
            "assert row.draft.text=='Restart fixture' and row.revision==1"
        )
        result = subprocess.run(
            [sys.executable, '-B', '-c', program,
             str(self.root / MEMORY_DIRECTORY / MEMORY_DATABASE), row.record_id],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def test_external_configuration_cannot_enable_storage(self):
        with self.assertRaises(ValueError):
            initialize_project_memory(self.config + '-external', enabled=True)
        self.assertFalse(self.root.exists())

    def test_foreign_db_is_not_repurposed(self):
        directory = self.root / MEMORY_DIRECTORY
        directory.mkdir(parents=True, mode=0o700)
        db = directory / MEMORY_DATABASE
        with closing(sqlite3.connect(db)) as connection, connection:
            connection.execute('CREATE TABLE foreign_data (val TEXT)')
            connection.execute("INSERT INTO foreign_data VALUES ('unchanged')")
        with self.assertRaises(ValueError):
            initialize_project_memory(self.config, enabled=True)
        with closing(sqlite3.connect(db)) as connection, connection:
            self.assertEqual(connection.execute('SELECT val FROM foreign_data').fetchone(),
                             ('unchanged',))

    @unittest.skipUnless(os.name == 'posix', 'POSIX ownership/mode check')
    def test_shared_directory_is_rejected(self):
        directory = self.root / MEMORY_DIRECTORY
        directory.mkdir(parents=True, mode=0o755)
        directory.chmod(0o755)
        with self.assertRaises(PermissionError):
            initialize_project_memory(self.config, enabled=True)
        self.assertFalse((directory / MEMORY_DATABASE).exists())

    def test_redirected_directory_is_rejected(self):
        self.root.mkdir(parents=True)
        other = self.root.parent / 'other'
        other.mkdir()
        try:
            (self.root / MEMORY_DIRECTORY).symlink_to(other, target_is_directory=True)
        except OSError:
            self.skipTest('Directory symlink unavailable')
        with self.assertRaises(ValueError):
            initialize_project_memory(self.config, enabled=True)
        self.assertFalse((other / MEMORY_DATABASE).exists())


if __name__ == '__main__':
    unittest.main()
