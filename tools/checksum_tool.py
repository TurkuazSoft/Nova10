# 📄 Dosya Yolu: /nova9/tools/checksum_tool.py
# 📌 Amac: Checkpoint payload butunluk checksum degerini hesaplamak
# 📌 Tool - Python
# Version: 1.3.0
# Aciklama: SHA256 checksum hesaplamasini Service katmanindan ayirir.

# Bagimli Oldugu Katman: Tool

from hashlib import sha256


class ChecksumTool:
    def sha256_text(self, value: str) -> str:
        return sha256(value.encode("utf-8")).hexdigest()
