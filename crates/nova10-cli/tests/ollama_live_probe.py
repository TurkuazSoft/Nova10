# Dosya Yolu: REPO_ROOT/crates/nova10-cli/tests/ollama_live_probe.py
# Amac: Explicit gercek yerel model ile kanonik CLI smoke testi
# Modul - Python
# Version: 0.1.0
# Aciklama: Opt-in; no automatic model downloads or fixture fallback
# Bagimli Oldugu Katman: Test | Intelligence

"""Run only with an explicitly trusted, locally configured Ollama server."""

import argparse
import io
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

HEADER = b"NOVA10-UI/1\n"
PROMPT = "Türkiye’nin başkenti hangi şehirdir? Sadece şehir adını yaz."
MAX_FRAME = 16385
MAX_TRANSCRIPT = len(HEADER) + 5 * (4 + MAX_FRAME)
TIMEOUT = 405


def prompts_for(token):
    if not re.fullmatch(r"NOVA[0-9A-F]{8}", token):
        raise ValueError("invalid synthetic token")
    return (
        PROMPT,
        f"Bu oturumdaki doğrulama kodum {token}. Sadece TAMAM yaz.",
        "Doğrulama kodum neydi? Yalnızca kodu yaz.",
    )


def frame(kind, text=""):
    body = bytes([kind]) + text.encode("utf-8")
    return len(body).to_bytes(4, "big") + body


def receive(stream):
    length = stream.read(4)
    if len(length) != 4:
        raise ValueError("incomplete response frame")
    size = int.from_bytes(length, "big")
    if not 1 <= size <= MAX_FRAME:
        raise ValueError("invalid response size")
    body = stream.read(size)
    if len(body) != size:
        raise ValueError("truncated response")
    return body[0], body[1:].decode("utf-8")


# @dev-id NOVA10-PY-ALPHA-002
# @purpose GUI ile ayni uc adimli kesin yanit kontratini dogrular.
# @reason Serbest metin satirlari gercek mesaj sinirlarini kanitlamaz.
# @contract One explicit framed session; no fixture, pull or retry.
def verify_transcript(raw, version, token):
    prompts_for(token)
    if len(raw) > MAX_TRANSCRIPT:
        raise ValueError("oversized transcript")
    stream = io.BytesIO(raw)
    if stream.read(len(HEADER)) != HEADER:
        raise ValueError("invalid protocol header")
    if receive(stream) != (5, version + "\nollama"):
        raise ValueError("invalid provider readiness")
    for step in range(3):
        kind, answer = receive(stream)
        if kind != 1:
            raise ValueError("unexpected reply event")
        answer = answer.strip()
        valid = (
            bool(re.fullmatch(r"ankara[.!]?", answer.casefold())) if step == 0
            else answer.casefold() == "tamam" if step == 1
            else answer == token
        )
        if not valid:
            raise ValueError(f"answer mismatch at step {step + 1}")
    if receive(stream) != (3, "") or stream.read(1):
        raise ValueError("unexpected terminal event")


def probe(binary, python, model, token):
    if not binary.is_absolute() or not binary.is_file():
        raise ValueError("absolute trusted executable required")
    if not python.is_absolute() or not python.is_file():
        raise ValueError("absolute trusted Python required")
    version_result = subprocess.run(
        [str(binary), "--version"], capture_output=True, timeout=5, check=False,
    )
    version = version_result.stdout.decode("utf-8").strip()
    if version_result.returncode or not re.fullmatch(r"NOVA10 [0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("invalid CLI version")
    payload = b"".join(frame(1, prompt) for prompt in prompts_for(token)) + frame(3)
    started = time.monotonic_ns()
    completed = subprocess.run(
        [str(binary), "chat", "--interactive", "--framed", "--provider", "ollama",
         "--model", model, "--python", str(python)],
        input=payload, capture_output=True, timeout=TIMEOUT, check=False,
    )
    elapsed_ns = time.monotonic_ns() - started
    if completed.returncode:
        raise ValueError("CLI or local provider error")
    verify_transcript(completed.stdout, version.removeprefix("NOVA10 "), token)
    return elapsed_ns


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    try:
        elapsed_ns = probe(args.binary, Path(sys.executable), args.model,
                           "NOVA" + secrets.token_hex(4).upper())
    except (ValueError, OSError, subprocess.TimeoutExpired):
        print("[FAIL] Three-step local model smoke; answer, protocol, provider or timeout")
        return 1
    print("[PASS] Three-step Turkish and conversation memory smoke (not model authenticity proof)")
    print(f"Observed CLI session duration: {elapsed_ns / 1_000_000_000:.3f} s (not inference-only)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
