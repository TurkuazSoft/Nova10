# 📄 Dosya Yolu: /nova9/services/goal_admission_config_service.py
# 📌 Amac: Goal admission YAML policy ayarlarini typed config modeline donusturmek
# 📌 Service - Python
# Version: 1.14.4
# Aciklama: TTL, global limitler ve principal authority profile capability/resource/risk ceiling kurallarini fail-closed dogrular.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.goal_admission_contracts import (
    GoalAdmissionConfig,
    GoalAuthorityProfileConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class GoalAdmissionConfigService:
    FILE_GOAL_ADMISSION = "goal_admission.yml"

    ERROR_CONFIG_SECTION = (
        "GOAL_ADMISSION_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "GOAL_ADMISSION_CONFIG_VALUE_INVALID"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> GoalAdmissionConfig:
        root = Path(config_directory)
        source = self._section(
            self._loader.load(
                str(
                    root
                    / self.FILE_GOAL_ADMISSION
                )
            ),
            "goal_admission",
        )

        risk_min = self._integer(
            source,
            "risk_ceiling_min",
        )
        risk_max = self._integer(
            source,
            "risk_ceiling_max",
        )
        if risk_min > risk_max:
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )

        profiles_source = self._section(
            source,
            "authority_profiles",
        )
        profiles: dict[
            str,
            GoalAuthorityProfileConfig,
        ] = {}
        for profile_id, profile_source in (
            profiles_source.items()
        ):
            if (
                not isinstance(profile_id, str)
                or not profile_id.strip()
                or not isinstance(
                    profile_source,
                    dict,
                )
            ):
                raise ValueError(
                    self.ERROR_CONFIG_VALUE
                )
            profile_risk_max = self._integer(
                profile_source,
                "risk_ceiling_max",
            )
            if (
                profile_risk_max < risk_min
                or profile_risk_max > risk_max
            ):
                raise ValueError(
                    self.ERROR_CONFIG_VALUE
                )
            profiles[profile_id.strip()] = (
                GoalAuthorityProfileConfig(
                    risk_ceiling_max=(
                        profile_risk_max
                    ),
                    capability_patterns=(
                        self._string_set(
                            profile_source,
                            "capability_patterns",
                        )
                    ),
                    resource_patterns=(
                        self._string_set(
                            profile_source,
                            "resource_patterns",
                        )
                    ),
                )
            )
        if not profiles:
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )

        return GoalAdmissionConfig(
            default_ttl_seconds=(
                self._positive_integer(
                    source,
                    "default_ttl_seconds",
                )
            ),
            risk_ceiling_min=risk_min,
            risk_ceiling_max=risk_max,
            max_title_bytes=self._positive_integer(
                source,
                "max_title_bytes",
            ),
            max_capability_count=(
                self._positive_integer(
                    source,
                    "max_capability_count",
                )
            ),
            max_resource_count=(
                self._positive_integer(
                    source,
                    "max_resource_count",
                )
            ),
            authority_profiles=profiles,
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

    def _integer(
        self,
        source: dict,
        key: str,
    ) -> int:
        value = source.get(key)
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value

    def _string_set(
        self,
        source: dict,
        key: str,
    ) -> frozenset[str]:
        value = source.get(key)
        if (
            not isinstance(value, list)
            or not value
            or any(
                not isinstance(item, str)
                or not item.strip()
                for item in value
            )
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        normalized = frozenset(
            item.strip()
            for item in value
        )
        if len(normalized) != len(value):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return normalized

    def _positive_integer(
        self,
        source: dict,
        key: str,
    ) -> int:
        value = self._integer(
            source,
            key,
        )
        if value <= 0:
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value
