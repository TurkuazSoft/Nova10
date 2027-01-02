# 📄 Dosya Yolu: /nova9/tools/verify_v1_4_0.py
# 📌 Amac: Nova9 v1.4.0 Action Ledger invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.4.0
# Aciklama: Core dosyalarin ve kritik execution reliability policy kararlarinin varligini kontrol eder.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/action_ledger.yml",
    "services/action_contracts.py",
    "services/action_ledger_service.py",
    "services/action_recovery_service.py",
    "repositories/action_ledger_repository.py",
    "repositories/sqlite_action_ledger_repository.py",
    "tools/idempotency_key_tool.py",
    "tools/action_executor_adapter.py",
    "tools/action_adapter_registry.py",
    "controllers/action_controller.py",
    "views/action_view.py",
    "language/action_tr.yml",
)

EXPECTED_POLICY = (
    "intent_before_effect: true",
    "revalidate_authority_before_dispatch: true",
    "idempotency_key_mode: SAFE_RETRY",
    "probe_required_mode: RECONCILE_FIRST",
    "non_idempotent_mode: EFFECT_UNKNOWN",
    "automatic_retry_effect_unknown: false",
    "ledger_never_grants_authority: true",
)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    missing = [path for path in REQUIRED_FILES if not (root / path).exists()]
    if missing:
        print("VERIFY_FAIL")
        for path in missing:
            print(path)
        return 1

    config = (root / "config/action_ledger.yml").read_text(encoding="utf-8")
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
