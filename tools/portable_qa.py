# Dosya Yolu: REPO_ROOT/tools/portable_qa.py
# Amac: Windows portable QA baslangicinda guvenli yerel durum ve tarayici
# Modul - Python
# Version: 0.1.0
# Aciklama: Kanonik observation akisi icin yalitilmis kullanici durumu
# Bagimli Oldugu Katman: Tool | Controller

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit


# @dev-id NOVA10-PORTABLE-QA-001
# @contract Persistent QA-only state; never inherit model, memory or native grants.
def configure_portable_environment(environ, *, app_root=None):
    root = Path(app_root) if app_root is not None else Path(__file__).resolve().parents[2]
    marker = root / "package-manifest.json"
    if not marker.is_file() or marker.stat().st_size > 2_000_000:
        raise ValueError("NOVA10_PORTABLE_PACKAGE_MISSING")
    data = json.loads(marker.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("kind") != "windows-x64-portable-qa"
            or data.get("qa_only") is not True):
        raise ValueError("NOVA10_PORTABLE_PACKAGE_INVALID")
    local = Path(environ.get("LOCALAPPDATA") or ".")
    if not local.is_absolute() or not local.is_dir():
        raise ValueError("NOVA10_LOCALAPPDATA_MISSING")
    local = local.resolve(strict=True)
    state = local / "Nova10-QA"
    if state.resolve() != state or (state.exists() and not state.is_dir()):
        raise ValueError("NOVA10_PORTABLE_STATE_REDIRECTED")
    for name in ("NOVA10_WEBUI_CHAT_FIXTURE", "NOVA10_WEBUI_OLLAMA_MODEL",
                 "NOVA10_WEBUI_MEMORY_STORAGE", "NOVA10_WEBUI_MEMORY_GRANT", "NOVA10_WEBUI_TASK_GRANT", "NOVA10_WEBUI_SKILL_GRANT",
                 "NOVA10_NATIVE_WORKER_HOST"):
        environ.pop(name, None)
    environ["LOCALAPPDATA"] = str(state)
    environ["NOVA10_WEBUI_ENABLED"] = "1"
    return state


# @dev-id NOVA10-PORTABLE-QA-002
# @contract Only the exact local root URL; no credentials/query or shell command.
def open_local_browser(url, *, opener=None):
    try:
        parts = urlsplit(url)
        if (parts.scheme != "http" or parts.hostname != "127.0.0.1"
                or parts.port is None or parts.netloc != f"127.0.0.1:{parts.port}"
                or not 1 <= parts.port <= 65535 or parts.path != "/"
                or parts.query or parts.fragment
                or url != f"http://127.0.0.1:{parts.port}/"):
            return False
        if opener is None:
            opener = os.startfile
        opener(url)
        return True
    except (OSError, ValueError, AttributeError):
        return False

# Desktop handoff uses a one-use fragment, never a query, log or API URL.
# It is consumed and removed by the local React entrypoint before any fetch.
# The backend still requires the ordinary single-use pairing secret.
def open_local_handoff(url, code, *, opener=None):
    if not isinstance(code, str) or re.fullmatch(r"[A-Za-z0-9_-]{43}", code) is None:
        return False
    try:
        parts = urlsplit(url)
        if (parts.scheme != "http" or parts.hostname != "127.0.0.1"
                or parts.port is None or not 1 <= parts.port <= 65535
                or url != f"http://127.0.0.1:{parts.port}/"):
            return False
        if opener is None:
            opener = os.startfile
        opener(url + "#nova10-pair=" + code)
        return True
    except (OSError, ValueError, AttributeError):
        return False
