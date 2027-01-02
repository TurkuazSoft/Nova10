# Dosya Yolu: REPO_ROOT/tools/project_memory_storage.py
# Amac: Kanonik runtime icin opt-in kalici hafiza repository kurulumu
# Tool - Python
# Version: 0.1.0
# Aciklama: Sabit OS veri kokunde ayri DB; veri okuma/yazma yetkisi vermez
# Bagimli Oldugu Katman: Repository | Tool

import os
import stat

from repositories.sqlite_project_memory import SQLiteProjectMemory
from tools import application_paths

MEMORY_DIRECTORY = 'memory'
MEMORY_DATABASE = 'project-memory.sqlite3'


def initialize_project_memory(config_directory: str, *, enabled: bool):
    # @dev-id NOVA10-PROJECTMEM-250
    # @purpose Prepare the persistent repository without granting memory access.
    # @reason Existing operator authentication or provider config is not disclosure authority.
    if type(enabled) is not bool:
        raise ValueError('PROJECT_MEMORY_STORAGE_CONFIG_INVALID')
    if not enabled:
        return None

    application_paths.require_bundled_config_directory(config_directory)
    root = application_paths.default_data_root()
    directory = root / MEMORY_DIRECTORY
    database = directory / MEMORY_DATABASE
    if directory.resolve() != directory or database.resolve() != database:
        raise ValueError('PROJECT_MEMORY_STORAGE_REDIRECTED')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.resolve() != directory or database.resolve() != database:
        raise ValueError('PROJECT_MEMORY_STORAGE_REDIRECTED')
    if os.name == 'posix':
        info = directory.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError('PROJECT_MEMORY_STORAGE_DIRECTORY_NOT_PRIVATE')
    if database.exists():
        info = database.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('PROJECT_MEMORY_STORAGE_DATABASE_INVALID')
        if os.name == 'posix' and info.st_uid != os.getuid():
            raise PermissionError('PROJECT_MEMORY_STORAGE_DATABASE_OWNER_INVALID')
    repository = SQLiteProjectMemory(database)
    repository.initialize()
    return repository
