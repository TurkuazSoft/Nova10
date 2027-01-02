# Dosya Yolu: REPO_ROOT/tools/workspace_storage.py
# Amac: Workspace DB icin ayri uygulama veri koku
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: OS data root, private directory, mevcut Nova9 ve memory DB'ye dokunmaz
# Bagimli Oldugu Katman: Repository | Tool

import os
import stat
from repositories.sqlite_workspace import SQLiteWorkspace
from tools.application_paths import default_data_root, require_bundled_config_directory

def initialize_workspace(config_directory):
    require_bundled_config_directory(config_directory)
    directory = default_data_root() / "workspace"
    database = directory / "workspace.sqlite3"
    if directory.resolve()!=directory or database.resolve()!=database:
        raise ValueError("WORKSPACE_STORAGE_REDIRECTED")
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    if directory.resolve()!=directory or database.resolve()!=database:
        raise ValueError("WORKSPACE_STORAGE_REDIRECTED")
    if os.name=="posix":
        info=directory.stat()
        if info.st_uid!=os.getuid() or info.st_mode & 0o077:
            raise PermissionError("WORKSPACE_STORAGE_NOT_PRIVATE")
    if database.exists():
        info=database.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
            raise ValueError("WORKSPACE_STORAGE_INVALID")
        if os.name=="posix" and (info.st_uid!=os.getuid() or info.st_mode & 0o077):
            raise PermissionError("WORKSPACE_STORAGE_NOT_PRIVATE")
    else:
        descriptor=os.open(database,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        os.close(descriptor)
    repository=SQLiteWorkspace(database)
    repository.initialize()
    return repository
