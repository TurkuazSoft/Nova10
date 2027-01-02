# 📄 Dosya Yolu: /nova9/views/operator_cli_view.py
# 📌 Amac: Operator CLI result modellerini stable JSON output'a donusturmek
# 📌 View - Python
# Version: 1.12.0
# Aciklama: Basarili read komutlari ve fail-closed CLI hatalari icin stable output semasi saglar.

# Bagimli Oldugu Katman: View

from services.operator_cli_contracts import (
    OperatorCliResult,
)


class OperatorCliView:
    def render(
        self,
        result: OperatorCliResult,
    ) -> dict:
        return {
            "ok": True,
            "command": result.command.value,
            "data": result.data,
        }

    def render_failure(
        self,
        error_code: str,
    ) -> dict:
        return {
            "ok": False,
            "error_code": error_code,
        }
