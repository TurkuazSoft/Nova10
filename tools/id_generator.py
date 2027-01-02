# 📄 Dosya Yolu: /nova9/tools/id_generator.py
# 📌 Amac: Domain nesneleri icin benzersiz kimlik uretmek
# 📌 Tool - Python
# Version: 1.3.0
# Aciklama: UUID uretimini Service katmanindan ayiran dis arac adaptoru.

# Bagimli Oldugu Katman: Tool

from uuid import uuid4


class IdGenerator:
    def new_id(self) -> str:
        return str(uuid4())
