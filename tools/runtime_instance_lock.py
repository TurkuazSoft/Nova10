# Dosya Yolu: REPO_ROOT/tools/runtime_instance_lock.py
# Amac: Ayni Nova10 veri kokunde tek ana runtime sureci calistirmak
# Modul - Python
# Version: 0.1.0
# Aciklama: OS dosya kilidi; surec sonlandiginda otomatik serbest kalir
# Bagimli Oldugu Katman: Tool

import errno
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class RuntimeInstanceBusyError(RuntimeError):
    pass


LOCK_FILE_NAME = "runtime.lock"


@contextmanager
def hold_runtime_instance(data_root: Path) -> Iterator[None]:
    if sys.platform != "win32" and not sys.platform.startswith("linux"):
        raise OSError("NOVA10_INSTANCE_PLATFORM_UNSUPPORTED")
    data_root.mkdir(parents=True, exist_ok=True)
    path = data_root / LOCK_FILE_NAME
    if path.is_symlink():
        raise OSError("NOVA10_INSTANCE_PATH_INVALID")

    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    try:
        try:
            if sys.platform == "win32":
                import msvcrt

                os.lseek(descriptor, 0, os.SEEK_SET)
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise RuntimeInstanceBusyError("NOVA10_INSTANCE_ALREADY_RUNNING") from exc
            raise
        yield
    finally:
        # Closing the non-inheritable descriptor releases the OS lock.
        # Never unlink the lock file: another process may be opening it.
        os.close(descriptor)
