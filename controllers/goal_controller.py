# 📄 Dosya Yolu: /nova9/controllers/goal_controller.py
# 📌 Amac: Goal status ve lifecycle requestlerini Service katmanina iletmek
# 📌 Controller - Python
# Version: 1.3.0
# Aciklama: Controller logic tutmaz; request verisini alip GoalRegistryService cagirir.

# Bagimli Oldugu Katman: Controller

from services.goal_contracts import GoalState
from services.goal_registry_service import GoalRegistryService
from views.goal_view import GoalView


class GoalController:
    def __init__(self, goal_service: GoalRegistryService, goal_view: GoalView) -> None:
        self._goal_service = goal_service
        self._goal_view = goal_view

    def get_status(self, goal_id: str) -> dict:
        return self._goal_view.render(self._goal_service.get_goal(goal_id))

    def pause(self, goal_id: str) -> dict:
        return self._goal_view.render(
            self._goal_service.transition(goal_id, GoalState.PAUSED)
        )

    def cancel(self, goal_id: str) -> dict:
        return self._goal_view.render(
            self._goal_service.transition(goal_id, GoalState.CANCELLED)
        )
