# 📄 Dosya Yolu: /nova9/views/control_plane_command_view.py
# 📌 Amac: ControlPlaneCommandReceipt nesnesini stable API response verisine serialize etmek
# 📌 View - Python
# Version: 1.10.8
# Aciklama: Command operation, resource, target, final state ve replay bilgisini JSON-ready mappinge cevirir.

# Bagimli Oldugu Katman: View

from services.control_plane_command_contracts import (
    ControlPlaneCommandReceipt,
)


class ControlPlaneCommandView:
    def render(
        self,
        receipt: ControlPlaneCommandReceipt,
    ) -> dict:
        return {
            "request_id": receipt.request_id,
            "operation": receipt.operation.value,
            "resource_id": receipt.resource_id,
            "target_value": receipt.target_value,
            "result_state": receipt.result_state,
            "replayed": receipt.replayed,
        }
