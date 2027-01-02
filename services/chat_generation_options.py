# Dosya Yolu: REPO_ROOT/services/chat_generation_options.py
# Amac: Sinirli, acikca secilmis yerel metin uretim ayarlari
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Sadece sohbet parametreleri; arac veya yetki secimi yok
# Bagimli Oldugu Katman: Service | Provider

import math


def validate_generation_options(value):
    """Return a fresh, canonical bounded mapping; omitted options stay omitted."""
    if type(value) is not dict or not value or not set(value) <= {"temperature", "top_p", "num_predict"}:
        raise ValueError("CHAT_GENERATION_OPTIONS_INVALID")
    result = {}
    for key in ("temperature", "top_p"):
        if key in value:
            number = value[key]
            lower, upper = (0, 1.5) if key == "temperature" else (.05, 1)
            # Range checks first also reject arbitrary-size integer inputs.
            if type(number) not in (int, float) or not lower <= number <= upper or not math.isfinite(number):
                raise ValueError("CHAT_GENERATION_OPTIONS_INVALID")
            result[key] = float(number) or 0.0
    if "num_predict" in value:
        number = value["num_predict"]
        if type(number) is not int or not 128 <= number <= 2048:
            raise ValueError("CHAT_GENERATION_OPTIONS_INVALID")
        result["num_predict"] = number
    return result
