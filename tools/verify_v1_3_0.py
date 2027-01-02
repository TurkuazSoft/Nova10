# 📄 Dosya Yolu: /nova9/tools/verify_v1_3_0.py
# 📌 Amac: Nova9 v1.3.0 Durable Goal Registry invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.3.0
# Aciklama: Storage, state machine, checkpoint ve recovery dosyalarinin varligini ve kritik policy kararlarini kontrol eder.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/goal_registry.yml",
    "services/goal_contracts.py",
    "services/goal_registry_service.py",
    "services/goal_recovery_service.py",
    "repositories/goal_registry_repository.py",
    "repositories/sqlite_goal_registry_repository.py",
    "tools/id_generator.py",
    "tools/system_clock.py",
    "tools/checksum_tool.py",
    "controllers/goal_controller.py",
    "views/goal_view.py",
    "language/goal_tr.yml",
)


EXPECTED_POLICY = (
    "journal_mode: WAL",
    "synchronous: FULL",
    "require_presence: false",
    "require_valid_authority_envelope: true",
)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    missing = [path for path in REQUIRED_FILES if not (root / path).exists()]
    if missing:
        print("VERIFY_FAIL")
        for path in missing:
            print(path)
        return 1

    config = (root / "config/goal_registry.yml").read_text(encoding="utf-8")
    absent = [item for item in EXPECTED_POLICY if item not in config]
    if absent:
        print("VERIFY_FAIL")
        for item in absent:
            print(item)
        return 2

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
