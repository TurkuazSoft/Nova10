# 📄 Dosya Yolu: /nova9/tools/yaml_config_loader.py
# 📌 Amac: Nova9 YAML config dosyalarini safe_load ile okumak
# 📌 Tool - Python
# Version: 1.8.0
# Aciklama: File IO ve YAML parse detayini BootstrapConfigService katmanindan izole eder.

# Bagimli Oldugu Katman: Tool

from pathlib import Path

import yaml


class YamlConfigLoader:
    ERROR_CONFIG_MISSING = "BOOTSTRAP_CONFIG_MISSING"
    ERROR_CONFIG_ROOT = "BOOTSTRAP_CONFIG_ROOT_INVALID"

    def load(self, path: str) -> dict:
        config_path = Path(path)
        if not config_path.is_file():
            raise ValueError(self.ERROR_CONFIG_MISSING)

        data = yaml.safe_load(
            config_path.read_text(encoding="utf-8")
        )
        if not isinstance(data, dict):
            raise ValueError(self.ERROR_CONFIG_ROOT)
        return data
