# Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/chat/ollama.py
# Amac: Sabit loopback Ollama sohbet adaptoru
# Modul - Python
# Version: 0.1.0
# Aciklama: Bounded single-turn JSON; no tools, redirects or auto downloads
# Bagimli Oldugu Katman: Intelligence | Provider

"""Embedded, trusted adapter; the configured Ollama server must be local-only."""

import http.client
import json
import re
import sys

HOST = "127.0.0.1"
PORT = 11434
MAX_PROMPT = 4096
MAX_HTTP_BODY = 262144
MAX_RESPONSE = 16384
MODEL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}:[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON member")
        result[key] = value
    return result


# @dev-id NOVA10-PY-ALPHA-001
# @purpose Explicit local model ile tek metin sohbeti.
# @contract No tools, shell, proxy, redirect, pull or model selection by peer.
def chat(model, prompt, port=PORT):
    if not MODEL_PATTERN.fullmatch(model) or "cloud" in model.lower():
        raise ValueError("unsupported model tag")
    if not prompt.strip() or len(prompt.encode("utf-8")) > MAX_PROMPT:
        raise ValueError("invalid prompt")
    request = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"num_predict": 512},
        },
        ensure_ascii=False,
    ).encode("utf-8")
    connection = http.client.HTTPConnection(HOST, port, timeout=90)
    try:
        connection.request("POST", "/api/chat", body=request, headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Connection": "close",
        })
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("provider rejected request")
        raw = response.read(MAX_HTTP_BODY + 1)
        if len(raw) > MAX_HTTP_BODY:
            raise ValueError("oversized provider response")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(data, dict) or data.get("done") is not True or "error" in data:
            raise ValueError("incomplete provider response")
        if data.get("model") != model:
            raise ValueError("unexpected model")
        message = data.get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            raise ValueError("unexpected message")
        if message.get("tool_calls"):
            raise ValueError("tool call rejected")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("empty response")
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_RESPONSE:
            raise ValueError("oversized content")
        return encoded
    finally:
        connection.close()


def main():
    if len(sys.argv) != 2:
        return 2
    try:
        raw = sys.stdin.buffer.read(MAX_PROMPT + 1)
        if len(raw) > MAX_PROMPT:
            return 2
        answer = chat(sys.argv[1], raw.decode("utf-8"))
        sys.stdout.buffer.write(answer)
        sys.stdout.buffer.flush()
        return 0
    except (OSError, ValueError, http.client.HTTPException, RecursionError):
        return 2


if __name__ == "__main__":
    sys.exit(main())
