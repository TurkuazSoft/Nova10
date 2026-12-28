# Dosya Yolu: REPO_ROOT/services/web_workspace_chat.py
# Amac: Oturumlu, atomik ve sinirli test sohbeti
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Yalniz deterministik fixture; AI veya native yetki yok
# Bagimli Oldugu Katman: Repository | Service

import hashlib
import json

from services.web_workspace_data import identifier, _now, _text

FIXTURE_MODEL = "FIXTURE - AI modeli değil"


def _fixture_reply(history, question):
    # PR #3 fixture's explicit non-AI label and byte-count contract.
    return (f"[FIXTURE - AI MODELİ DEĞİL] Girdi alındı: {len(question.encode('utf-8'))} UTF-8 bayt. "
            f"Kayıtlı önceki mesaj: {len(history)}.")


class WorkspaceFixtureChat:
    def __init__(self, repository):
        self._repo = repository

    def models(self):
        return [{"name": FIXTURE_MODEL}]

    def submit(self, fields):
        if set(fields) != {"model", "mode", "conversation_id", "request_id", "messages"}:
            raise ValueError("CHAT_FIELDS_INVALID")
        if fields["model"] != FIXTURE_MODEL or fields["mode"] not in ("Auto", "Ask"):
            raise ValueError("CHAT_MODEL_OR_MODE_DENIED")
        conversation_id, request_id = identifier(fields["conversation_id"]), identifier(fields["request_id"])
        messages = fields["messages"]
        # The client supplies only the new input, never authoritative history.
        if type(messages) is not list or len(messages) != 1 or type(messages[0]) is not dict:
            raise ValueError("CHAT_MESSAGES_INVALID")
        message = messages[0]
        if set(message) != {"role", "content"} or message["role"] != "user":
            raise ValueError("CHAT_MESSAGES_INVALID")
        question = _text(message["content"], 4096)
        if len(question.encode("utf-8")) > 4096:
            raise ValueError("CHAT_MESSAGE_TOO_LARGE")
        fingerprint = hashlib.sha256(json.dumps([fields["model"], fields["mode"], question],
            ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()
        self._repo.record_fixture_turn(conversation_id, request_id, fingerprint, question, _fixture_reply, _now())
        return {"ok": True, "job_id": request_id}

    def poll(self, request_id):
        result = self._repo.read_chat_result(identifier(request_id))
        return {"ok": True, "status": "completed", "answer": result["answer"],
                "inference_mode": "Ask", "provider": "fixture"}
