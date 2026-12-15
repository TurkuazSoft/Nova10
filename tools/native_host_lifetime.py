# Dosya Yolu: REPO_ROOT/tools/native_host_lifetime.py
# Amac: Native host lifetime pipe kaybinda uygulama kapanisini istemek
# Tool - Python
# Version: 0.1.0
# Aciklama: Tek yonlu EOF/error stop bildirimi; komut veya yetki kanali degildir.
# Bagimli Oldugu Katman: Tool | OS

import os
import stat
from threading import Event, Thread


# @dev-id NOVA10-NATIVE-HOST-001
# @purpose Stop the observation runtime when the original host pipe is lost.
# @contract No commands, authentication or execution grant; borrowed input fd.
def start_host_lifetime_watch(stop_event: Event, fd: int) -> Thread:
    if not stat.S_ISFIFO(os.fstat(fd).st_mode):
        raise ValueError("NOVA10_NATIVE_HOST_PIPE_REQUIRED")

    def watch() -> None:
        try:
            # The host never writes data. EOF, a byte or an I/O error is terminal.
            os.read(fd, 1)
        except OSError:
            pass
        finally:
            stop_event.set()

    thread = Thread(target=watch, name="nova10-native-host-lifetime", daemon=True)
    thread.start()
    return thread
