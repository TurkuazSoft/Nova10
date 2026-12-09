# Dosya Yolu: REPO_ROOT/crates/nova10-cli/tests/ollama_live_probe.py
# Amac: Explicit gercek yerel model ile kanonik CLI smoke testi
# Modul - Python
# Version: 0.1.0
# Aciklama: Opt-in; no automatic model downloads or fixture fallback
# Bagimli Oldugu Katman: Test | Intelligence

"""Run only with an explicitly trusted, locally configured Ollama server."""

import argparse
import re
import subprocess
import sys
from pathlib import Path

PROMPT = "Türkiye'nin başkenti hangi şehirdir? Sadece şehir adını yaz."
EXPECTED = "ankara"
MAX_RESPONSE = 16384
TIMEOUT = 135


# @dev-id NOVA10-PY-ALPHA-002
# @purpose Kanonik Rust CLI uzerinden opt-in Turkce model smoke testi.
# @contract No inference authenticity proof; no fixture, pull or retry.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    binary = args.binary
    if not binary.is_absolute() or not binary.is_file():
        parser.error("binary must be an absolute trusted executable path")
    python = Path(sys.executable)
    if not python.is_absolute() or not python.is_file():
        parser.error("a trusted absolute Python executable is required")
    try:
        completed = subprocess.run(
            [
                str(binary), "chat", "--provider", "ollama",
                "--model", args.model, "--python", str(python),
            ],
            input=(PROMPT + "\n").encode("utf-8"),
            capture_output=True,
            check=False,
            timeout=TIMEOUT,
        )
        if completed.returncode != 0:
            print("[FAIL] CLI or local provider returned an error")
            return 1
        if len(completed.stdout) > MAX_RESPONSE + 2:
            print("[FAIL] Response exceeded the CLI limit")
            return 1
        response = completed.stdout.decode("utf-8").strip()
        if not response or "[FIXTURE" in response:
            print("[FAIL] Empty or fixture response")
            return 1
        if not re.search(r"\bankara\b", response.casefold()):
            print("[FAIL] Expected Turkish smoke-test answer not found")
            return 1
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        print("[FAIL] Local CLI communication or timeout")
        return 1
    print("[PASS] CLI Turkish response smoke test (not model authenticity proof)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
