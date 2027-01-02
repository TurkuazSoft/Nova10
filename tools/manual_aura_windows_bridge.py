# Dosya Yolu: REPO_ROOT/tools/manual_aura_windows_bridge.py
# Amac: Operatorun NOVA10 koduyla gercek AURA binary bridge testini tetiklemesi
# Modul - Python Tool
# Version: 1.34.2-preview
# Aciklama: Yetki olusturmaz; yalniz acik operator parametresi ile izinli windows.list
# Bagimli Oldugu Katman: Tool

import argparse
import json
import re
import sys
from pathlib import Path

from services.action_contracts import ExecutionOutcome
from tools.aura_windows_plugin_adapter import AuraWindowsPluginAdapter


def main() -> int:
    parser = argparse.ArgumentParser(
        description="AURA windows.list local Nova10 bridge (titles suppressed)"
    )
    parser.add_argument("--aura-binary", type=Path, required=True)
    parser.add_argument("--aura-sha256", required=True,
                        help="Independently verified SHA-256 of the Windows EXE")
    args = parser.parse_args()
    if re.fullmatch(r"[0-9a-fA-F]{64}", args.aura_sha256) is None:
        parser.error("--aura-sha256 must contain 64 hexadecimal digits")
    path = args.aura_binary
    if not path.is_absolute() or not path.is_file() or path.is_symlink():
        print("AURA_BRIDGE_BINARY_INVALID", file=sys.stderr)
        return 2

    # Never trust the digest calculated from the same unverified binary as its pin.
    adapter = AuraWindowsPluginAdapter(
        {"aura_binary": str(path), "aura_sha256": args.aura_sha256.lower()}
    )
    result = adapter.execute("windows.list", "{}", "manual-readonly-1")
    if result.outcome is not ExecutionOutcome.APPLIED:
        print(result.error_code or "AURA_BRIDGE_FAILED", file=sys.stderr)
        return 4
    data = json.loads(result.result_json)
    print(
        "AURA_BRIDGE_WINDOWS_COUNT=" + str(len(data["windows"])) +
        " truncated=" + str(data["truncated"]).lower()
    )
    # Never print window titles, full process inventory, tokens or CLI stderr.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
