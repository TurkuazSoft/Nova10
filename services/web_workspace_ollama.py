# Dosya Yolu: REPO_ROOT/services/web_workspace_ollama.py
# Amac: Acikca secilmis yerel Ollama metin saglayicisi
# Modul - Python Provider
# Version: 0.1.0
# Aciklama: PR3 alpha HTTP kontrati; arac, pull, proxy ve fallback yok
# Bagimli Oldugu Katman: Service | Intelligence

import http.client
import json
import re
import socket
from threading import Timer

MODEL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}:[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
MAX_BODY = 262144
MAX_CONTEXT = 32768
MAX_RESPONSE = 16384


class LocalModelError(ValueError):
    pass


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise LocalModelError("PROVIDER_RESPONSE_INVALID")
    return result


class LocalOllamaProvider:
    """Trusted operator-selected installed local model; never auto-selects or downloads."""
    def __init__(self, model=None, *, port=11434, expected_digest=None):
        if model is not None and (type(model) is not str or not MODEL_PATTERN.fullmatch(model) or "cloud" in model.lower()):
            raise ValueError("OLLAMA_MODEL_INVALID")
        self.model = model
        self._expected_digest = expected_digest
        # Production composition uses the fixed default port. Override is only for isolated tests.
        self._port = port

    def _request(self, method, path, data=None, *, timeout=10):
        payload = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", self._port, timeout=timeout)
        timer = None
        try:
            connection.connect()
            sock = connection.sock
            def abort():
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            # Socket inactivity timeouts alone do not bound a trickle response.
            timer = Timer(timeout, abort)
            timer.daemon = True
            timer.start()
            connection.request(method, path, body=payload, headers={
                "Accept": "application/json", "Content-Type": "application/json", "Connection": "close"})
            response = connection.getresponse()
            if response.status != 200:
                raise LocalModelError("PROVIDER_UNAVAILABLE")
            raw = response.read(MAX_BODY + 1)
            if len(raw) > MAX_BODY:
                raise LocalModelError("PROVIDER_RESPONSE_INVALID")
            result = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            if type(result) is not dict or "error" in result:
                raise LocalModelError("PROVIDER_RESPONSE_INVALID")
            return result
        except LocalModelError:
            raise
        except (OSError, ValueError, http.client.HTTPException, RecursionError):
            raise LocalModelError("PROVIDER_UNAVAILABLE") from None
        finally:
            if timer is not None:
                timer.cancel()
            connection.close()

    def inventory(self):
        """Bounded local tag inventory; never download, expose paths or proxy."""
        models = self._request("GET", "/api/tags", timeout=3).get("models")
        if type(models) is not list or len(models) > 512:
            raise LocalModelError("PROVIDER_RESPONSE_INVALID")
        counts = {}
        valid = {}
        for row in models:
            if type(row) is not dict or type(row.get("name")) is not str:
                continue
            name = row["name"]
            if not MODEL_PATTERN.fullmatch(name) or "cloud" in name.lower():
                continue
            counts[name] = counts.get(name, 0) + 1
            digest = row.get("digest")
            if (row.get("remote_host") or row.get("remote_model")
                    or type(digest) is not str
                    or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", digest)):
                continue
            valid[name] = digest.removeprefix("sha256:")
        return {name: digest for name, digest in sorted(valid.items()) if counts[name] == 1}

    def _installed(self):
        digest = self.inventory().get(self.model)
        if digest is None or (self._expected_digest is not None and digest != self._expected_digest):
            raise LocalModelError("MODEL_NOT_INSTALLED")

    def respond(self, messages):
        if not 1 <= len(messages) <= 15 or len(messages)%2 != 1:
            raise LocalModelError("MESSAGE_CONTEXT_TOO_LONG")
        total = 0
        for i, message in enumerate(messages):
            role = "user" if i%2==0 else "assistant"
            content = message["content"]
            size = len(content.encode("utf-8"))
            total += size
            if (message["role"] != role or not content.strip()
                    or size > (4096 if role == "user" else MAX_RESPONSE) or total > MAX_CONTEXT):
                raise LocalModelError("MESSAGE_CONTEXT_TOO_LONG")
        self._installed()
        result = self._request("POST", "/api/chat", {
            "model": self.model, "messages": messages, "stream": False,
            "options": {"num_predict": 512}}, timeout=90)
        message = result.get("message")
        if (result.get("model") != self.model or result.get("done") is not True
                or type(message) is not dict or message.get("role") != "assistant"
                or message.get("tool_calls") or message.get("images")):
            raise LocalModelError("PROVIDER_RESPONSE_INVALID")
        answer = message.get("content")
        if (answer is None or answer == "" or (type(answer) is str and not answer.strip())) and message.get("thinking"):
            raise LocalModelError("MODEL_NO_FINAL_ANSWER")
        if type(answer) is not str or not answer.strip() or len(answer.encode("utf-8")) > MAX_RESPONSE:
            raise LocalModelError("PROVIDER_RESPONSE_INVALID")
        return answer
