# Dosya Yolu: REPO_ROOT/tools/runtime_readiness.py
# Amac: Nova10 gozlem runtime'inin yerel API ve gorev deposu erisimini dogrulamak
# Modul - Python
# Version: 0.1.0
# Aciklama: Mevcut authenticated GET istemcisi ile baslangic kontrolu
# Bagimli Oldugu Katman: Tool

from services.control_plane_contracts import ControlPlaneRoute
from tools.control_plane_client import ControlPlaneClient


class RuntimeReadinessError(RuntimeError):
    pass


def verify_observation_ready(client: ControlPlaneClient, expected_status: dict) -> None:
    status = client.get(ControlPlaneRoute.RUNTIME_STATUS)
    if (
        not isinstance(status, dict)
        or status.get("state") != "OBSERVING"
        or status != expected_status
    ):
        raise RuntimeReadinessError("NOVA10_RUNTIME_STATUS_MISMATCH")

    goals = client.get(ControlPlaneRoute.GOALS)
    if not isinstance(goals, list):
        raise RuntimeReadinessError("NOVA10_RUNTIME_GOAL_QUERY_INVALID")
