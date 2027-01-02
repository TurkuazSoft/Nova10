# 📄 Dosya Yolu: /nova9/views/runtime_host_view.py
# 📌 Amac: RuntimeHostStatus nesnesini executable veya transport katmanina serialize etmek
# 📌 View - Python
# Version: 1.9.14
# Aciklama: Startup recovery sayaclari, host state ve hata kodunu stable response sekline cevirir.

# Bagimli Oldugu Katman: View

from services.bootstrap_contracts import RuntimeHostStatus


class RuntimeHostView:
    def render(self, status: RuntimeHostStatus) -> dict:
        return {
            "state": status.state.value,
            "recovered_action_count": status.recovered_action_count,
            "recoverable_goal_count": status.recoverable_goal_count,
            "reconciled_worker_count": status.reconciled_worker_count,
            "recovered_scheduler_count": status.recovered_scheduler_count,
            "rehydrated_plugin_count": status.rehydrated_plugin_count,
            "last_error_code": status.last_error_code,
        }

    def render_failure(self, error_code: str) -> dict:
        return {
            "state": "FAILED",
            "recovered_action_count": 0,
            "recoverable_goal_count": 0,
            "reconciled_worker_count": 0,
            "recovered_scheduler_count": 0,
            "rehydrated_plugin_count": 0,
            "last_error_code": error_code,
        }
