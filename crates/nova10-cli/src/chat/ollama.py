# Dosya Yolu: REPO_ROOT/crates/nova10-cli/src/chat/ollama.py
# Amac: Sabit loopback Ollama sohbet adaptoru
# Modul - Python
# Version: 0.1.0
# Aciklama: Bounded conversation JSON; no tools, redirects or auto downloads
# Bagimli Oldugu Katman: Intelligence | Provider

"""Embedded, trusted adapter; the configured Ollama server must be local-only."""

import http.client
import json
import re
import sys

HOST = "127.0.0.1"
PORT = 11434
MAX_PROMPT = 4096
MAX_CONTEXT = 32768
MAX_MESSAGES = 15
FRAME_HEADER = b"NOVA10-CHAT/1\n"
MAX_FRAME = len(FRAME_HEADER) + 1 + 4 * MAX_MESSAGES + MAX_CONTEXT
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
    return chat_messages(model, [{"role": "user", "content": prompt}], port)


def decode_frame(raw):
    if len(raw) > MAX_FRAME or not raw.startswith(FRAME_HEADER):
        raise ValueError("invalid conversation frame")
    pos = len(FRAME_HEADER)
    if pos >= len(raw):
        raise ValueError("missing count")
    count = raw[pos]
    pos += 1
    if count < 1 or count > MAX_MESSAGES or count % 2 != 1:
        raise ValueError("invalid message count")
    messages = []
    total = 0
    for index in range(count):
        if pos + 4 > len(raw):
            raise ValueError("truncated length")
        size = int.from_bytes(raw[pos:pos + 4], "big")
        pos += 4
        role = "user" if index % 2 == 0 else "assistant"
        limit = MAX_PROMPT if role == "user" else MAX_RESPONSE
        total += size
        if not 1 <= size <= limit or total > MAX_CONTEXT or pos + size > len(raw):
            raise ValueError("invalid message length")
        content = raw[pos:pos + size].decode("utf-8")
        pos += size
        if not content.strip():
            raise ValueError("empty message")
        messages.append({"role": role, "content": content})
    if pos != len(raw):
        raise ValueError("trailing bytes")
    return messages


def chat_messages(model, messages, port=PORT):
    if not MODEL_PATTERN.fullmatch(model) or "cloud" in model.lower():
        raise ValueError("unsupported model tag")
    if not 1 <= len(messages) <= MAX_MESSAGES or len(messages) % 2 != 1:
        raise ValueError("invalid conversation")
    total = 0
    for index, message in enumerate(messages):
        role = "user" if index % 2 == 0 else "assistant"
        content = message["content"]
        size = len(content.encode("utf-8"))
        limit = MAX_PROMPT if role == "user" else MAX_RESPONSE
        total += size
        if message["role"] != role or not content.strip() or size > limit or total > MAX_CONTEXT:
            raise ValueError("invalid message")
    request = json.dumps(
        {
            "model": model,
            "messages": messages,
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
        raw = sys.stdin.buffer.read(MAX_FRAME + 1)
        answer = chat_messages(sys.argv[1], decode_frame(raw))
        sys.stdout.buffer.write(answer)
        sys.stdout.buffer.flush()
        return 0
    except (OSError, ValueError, http.client.HTTPException, RecursionError):
        return 2


if __name__ == "__main__":
    sys.exit(main())
