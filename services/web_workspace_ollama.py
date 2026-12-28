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

# Ollama short tags, namespaced models and already-installed HF GGUF tags.
# Identifiers are data only; HTTP always targets the fixed loopback server.
MODEL_NAME_MAX = 256
MODEL_PATTERN = re.compile(
    r"(?:(?P<registry>hf\.co|registry\.ollama\.ai)/)?"
    r"(?:(?P<namespace>[A-Za-z0-9][A-Za-z0-9_-]{0,63})/)?"
    r"(?P<model>[A-Za-z0-9][A-Za-z0-9_.-]{0,127})"
    r"(?::(?P<tag>[A-Za-z0-9][A-Za-z0-9_.-]{0,63}))?",
    re.IGNORECASE,
)


def model_identity(value):
    """Validate and normalize aliases solely for identity comparisons."""
    if type(value) is not str or len(value) > MODEL_NAME_MAX or "cloud" in value.lower():
        return None
    match = MODEL_PATTERN.fullmatch(value)
    if match is None:
        return None
    registry, namespace, model, tag = match.group("registry", "namespace", "model", "tag")
    if registry is not None and namespace is None:
        return None
    return ((registry or "registry.ollama.ai").lower(), (namespace or "library").lower(),
            model.lower(), (tag or "latest").lower())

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
    def __init__(self, model=None, *, port=11434, expected_digest=None, guard=None):
        if model is not None and model_identity(model) is None:
            raise ValueError("OLLAMA_MODEL_INVALID")
        self.model = model
        self._expected_digest = expected_digest
        self._guard = guard
        # Production composition uses the fixed default port. Override is only for isolated tests.
        self._port = port

    def _request(self, method, path, data=None, *, timeout=10):
        if self._guard is not None:
            self._guard()
        payload = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", self._port, timeout=timeout)
        timer = None
        try:
            connection.connect()
            if self._guard is not None:
                self._guard()  # connected socket must still belong to the owned listener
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
            identity = model_identity(name)
            if identity is None:
                continue
            counts[identity] = counts.get(identity, 0) + 1
            digest = row.get("digest")
            if (row.get("remote_host") or row.get("remote_model")
                    or ("model" in row and model_identity(row["model"]) != identity)
                    or type(digest) is not str
                    or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", digest)):
                continue
            valid[name] = (identity, digest.removeprefix("sha256:"))
        return {name: digest for name, (identity, digest) in sorted(valid.items())
                if counts[identity] == 1}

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
        if (model_identity(result.get("model")) != model_identity(self.model) or result.get("done") is not True
                or type(message) is not dict or message.get("role") != "assistant"
                or message.get("tool_calls") or message.get("images")):
            raise LocalModelError("PROVIDER_RESPONSE_INVALID")
        answer = message.get("content")
        if (answer is None or answer == "" or (type(answer) is str and not answer.strip())) and message.get("thinking"):
            raise LocalModelError("MODEL_NO_FINAL_ANSWER")
        if type(answer) is not str or not answer.strip() or len(answer.encode("utf-8")) > MAX_RESPONSE:
            raise LocalModelError("PROVIDER_RESPONSE_INVALID")
        return answer
