# 📄 Dosya Yolu: /nova9/services/semantic_milestone_config_service.py
# 📌 Amac: Semantic milestone YAML policy ayarlarini typed config modeline donusturmek
# 📌 Service - Python
# Version: 1.21.0
# Aciklama: Graph, contract ve verification evidence limitlerini fail-closed dogrular.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.semantic_milestone_contracts import (
    SemanticMilestoneConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class SemanticMilestoneConfigService:
    FILE_SEMANTIC_MILESTONE = "semantic_milestone.yml"

    ERROR_CONFIG_SECTION = (
        "SEMANTIC_MILESTONE_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "SEMANTIC_MILESTONE_CONFIG_VALUE_INVALID"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> SemanticMilestoneConfig:
        root = Path(config_directory)
        source = self._section(
            self._loader.load(
                str(
                    root
                    / self.FILE_SEMANTIC_MILESTONE
                )
            ),
            "semantic_milestone",
        )
        return SemanticMilestoneConfig(
            max_milestones_per_goal=(
                self._positive_integer(
                    source,
                    "max_milestones_per_goal",
                )
            ),
            max_dependencies_per_milestone=(
                self._positive_integer(
                    source,
                    "max_dependencies_per_milestone",
                )
            ),
            success_contract_max_bytes=(
                self._positive_integer(
                    source,
                    "success_contract_max_bytes",
                )
            ),
            evidence_requirement_max_bytes=(
                self._positive_integer(
                    source,
                    "evidence_requirement_max_bytes",
                )
            ),
            max_evidence_refs=(
                self._positive_integer(
                    source,
                    "max_evidence_refs",
                )
            ),
            evidence_refs_max_bytes=(
                self._positive_integer(
                    source,
                    "evidence_refs_max_bytes",
                )
            ),
        )

    @staticmethod
    def _section(
        source: dict,
        key: str,
    ) -> dict:
        value = source.get(key)
        if not isinstance(value, dict):
            raise ValueError(
                SemanticMilestoneConfigService
                .ERROR_CONFIG_SECTION
            )
        return value

    @staticmethod
    def _positive_integer(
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
                SemanticMilestoneConfigService
                .ERROR_CONFIG_VALUE
            )
        return value
