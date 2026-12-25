# 📄 Dosya Yolu: /nova9/services/goal_control_contracts.py
# 📌 Amac: Operator tarafindan izin verilen goal lifecycle hedef state kontratini tanimlamak
# 📌 Service - Python
# Version: 1.19.0
# Aciklama: Runtime-owned state'leri operator mutation yuzeyinden ayirir ve public control hedeflerini merkezi tanimlar.

# Bagimli Oldugu Katman: Service

from services.goal_contracts import GoalState


OPERATOR_GOAL_TARGET_STATES = (
    GoalState.PAUSED,
    GoalState.READY,
    GoalState.CANCELLED,
)
