# 📄 Dosya Yolu: /nova9/tools/secret_store_mapping_parser.py
# 📌 Amac: Secret Store'dan okunan opaque string degeri strict string-to-string config mapping'e donusturmek
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Driver ve Plugin config resolverlar icin ortak JSON object validation uygular; secret govdesini error mesajina eklemez.

# Bagimli Oldugu Katman: Tool

import json
from typing import Mapping


class SecretStoreMappingParser:
    ERROR_FORMAT = (
        "SECRET_STORE_MAPPING_FORMAT_INVALID"
    )

    @classmethod
    def parse(
        cls,
        raw: str,
    ) -> Mapping[str, str]:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(
                cls.ERROR_FORMAT
            ) from exc
        if not isinstance(data, dict):
            raise ValueError(
                cls.ERROR_FORMAT
            )

        result: dict[str, str] = {}
        for key, value in data.items():
            if (
                not isinstance(key, str)
                or not key
                or not isinstance(value, str)
            ):
                raise ValueError(
                    cls.ERROR_FORMAT
                )
            result[key] = value
        return result
