# Dosya Yolu: REPO_ROOT/repositories/postgresql_workspace_chat_port.py
# Amac: PostgreSQL sohbet rezervasyonu ve gecikmis is sonucunun siniri
# Modul - Python Repository | BURAK DEV STANDARD
"""Candidate storage-only port; no provider, workers, fixture write or startup."""
from dataclasses import dataclass, field

from repositories.workspace_repository import ChatContextSnapshot
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from services.web_workspace_session import WorkspaceSession


@dataclass(frozen=True, repr=False)
class _Reservation:
    # Never return this in HTTP JSON, hand out only to a trusted caller
    # after its own model/scope authorization. IDs are not authority.
    issuer: object
    binding: object
    request_id: str
    conversation_id: str
    fingerprint: str
    generation: str


@dataclass(frozen=True)
class ChatReservation:
    snapshot: ChatContextSnapshot = field(repr=False)
    _fence: _Reservation = field(repr=False)


class PostgreSQLChatJobPort:
    """In-process candidate. Session locks cover only short DB operations."""

    def __init__(self, session: WorkspaceSession, repository: PostgreSQLWorkspacePreferences):
        self._session = session
        self._repository = repository

    def reserve(self, token, proof, conversation_id, request_id, fingerprint, question, *,
                requested_mode="Ask", file_selection=(), note_selection=(), answer_source="ollama-local"):
        def reserve_bound(binding):
            result = self._repository.reserve_chat_job_fenced(
                binding, conversation_id, request_id, fingerprint, question,
                requested_mode=requested_mode, file_selection=file_selection, note_selection=note_selection,
                answer_source=answer_source)
            if result is None:
                # Existing matching receipt never creates a second fence.
                return None
            snapshot, generation = result
            return ChatReservation(snapshot,_Reservation(self,binding,request_id,conversation_id,fingerprint,generation))
        return self._session.run_bound_write(token,proof,reserve_bound)

    def read_job(self, token, proof, request_id):
        return self._session.run_bound(token,proof,lambda binding:self._repository.read_chat_job(binding,request_id))

    def read_fixture_receipt(self, token, proof, request_id):
        return self._session.run_bound(token,proof,lambda binding:self._repository.read_chat_result(binding,request_id))

    def _fence(self, reservation):
        if (type(reservation) is not ChatReservation or type(reservation._fence) is not _Reservation
                or reservation._fence.issuer is not self):
            raise PermissionError("CHAT_RESERVATION_DENIED")
        return reservation._fence

    def finish(self, reservation, answer, updated_at, *, knowledge_citation=None, completion_status=""):
        fence = self._fence(reservation)
        return self._session.run_current_binding_write(fence.binding,lambda binding:
            self._repository.finish_chat_job_fenced(binding,fence.request_id,fence.conversation_id,
                fence.fingerprint,fence.generation,answer,updated_at,knowledge_citation=knowledge_citation,
                completion_status=completion_status))

    def fail(self, reservation, error):
        fence = self._fence(reservation)
        return self._session.run_current_binding_write(fence.binding,lambda binding:
            self._repository.fail_chat_job_fenced(binding,fence.request_id,fence.conversation_id,
                fence.fingerprint,fence.generation,error))
