# 📄 Dosya Yolu: /nova9/services/goal_plan_config_service.py
# 📌 Amac: Goal execution plan YAML policy ayarlarini typed config modeline donusturmek
# 📌 Service - Python
# Version: 1.15.0
# Aciklama: Step count, payload byte limitleri ve provider uniqueness policy'sini fail-closed dogrular.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.goal_plan_contracts import (
    GoalPlanConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class GoalPlanConfigService:
    FILE_GOAL_PLAN = "goal_execution_plan.yml"

    ERROR_CONFIG_SECTION = (
        "GOAL_PLAN_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "GOAL_PLAN_CONFIG_VALUE_INVALID"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> GoalPlanConfig:
        root = Path(config_directory)
        source = self._section(
            self._loader.load(
                str(root / self.FILE_GOAL_PLAN)
            ),
            "goal_execution_plan",
        )
        return GoalPlanConfig(
            max_steps=self._positive_integer(
                source,
                "max_steps",
            ),
            max_step_payload_bytes=(
                self._positive_integer(
                    source,
                    "max_step_payload_bytes",
                )
            ),
            max_total_payload_bytes=(
                self._positive_integer(
                    source,
                    "max_total_payload_bytes",
                )
            ),
            require_unique_provider=(
                self._boolean(
                    source,
                    "require_unique_provider",
                )
            ),
        )

    def _section(
        self,
        source: dict,
        key: str,
    ) -> dict:
        value = source.get(key)
        if not isinstance(value, dict):
            raise ValueError(
                self.ERROR_CONFIG_SECTION
            )
        return value

    def _positive_integer(
        self,
        source: dict,
        key: str,
    ) -> int:
        value = source.get(key)
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value <= 0
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value

    def _boolean(
        self,
        source: dict,
        key: str,
    ) -> bool:
        value = source.get(key)
        if not isinstance(value, bool):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value
