# Dosya Yolu: REPO_ROOT/services/workspace_files.py
# Amac: Projede kullanici secili pasif UTF-8 dosya kopyalarinin kontrati
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace Repository | Controller
# No filesystem path or automatic model access.
import base64
import binascii
import hashlib
import re
import unicodedata

FILE_LIMIT = 256 * 1024
UPLOAD_BODY_LIMIT = 4 * ((FILE_LIMIT + 2) // 3) + 2048
PROJECT_FILE_COUNT = 32
PROJECT_BYTES = 4 * 1024 * 1024
TOTAL_BYTES = 32 * 1024 * 1024
FILE_TYPES = {".txt", ".md", ".csv", ".json", ".log"}
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])(?:\.|$)", re.I)

def validate_file(name, content):
    if type(name) is not str or not isinstance(content, bytes):
        raise ValueError("FILE_INVALID")
    normalized = unicodedata.normalize("NFC", name)
    if (len(normalized.encode("utf-8")) > 180 or normalized != normalized.strip()
            or normalized.startswith(".") or normalized.endswith(".")
            or any(unicodedata.category(ch).startswith("C") or ch in '/\\:*?"<>|' for ch in normalized)
            or ".." in normalized or _RESERVED.match(normalized.split(".",1)[0].rstrip(" ."))
            or "." not in normalized or "." + normalized.rsplit(".", 1)[1].lower() not in FILE_TYPES):
        raise ValueError("FILE_NAME_INVALID")
    if not 0 < len(content) <= FILE_LIMIT:
        raise ValueError("FILE_SIZE_INVALID")
    decoded = content.decode("utf-8", errors="strict")
    if any(unicodedata.category(ch) in {"Cc","Cf"} and ch not in "\r\n\t\ufeff" for ch in decoded):
        raise ValueError("FILE_CONTENT_INVALID")
    return normalized, normalized.casefold(), hashlib.sha256(content).hexdigest()

def decode_upload(value):
    if type(value) is not str or len(value) > 4 * ((FILE_LIMIT + 2) // 3):
        raise ValueError("FILE_SIZE_INVALID")
    try:
        result = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("FILE_ENCODING_INVALID") from None
    if base64.b64encode(result).decode("ascii") != value:
        raise ValueError("FILE_ENCODING_INVALID")
    return result
