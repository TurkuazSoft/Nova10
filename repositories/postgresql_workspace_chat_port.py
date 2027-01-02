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
        return self._session.run_bound_write(token,proof,lambda binding:
            self.reserve_bound(binding,conversation_id,request_id,fingerprint,question,
                requested_mode=requested_mode,file_selection=file_selection,note_selection=note_selection,
                answer_source=answer_source))

    def reserve_bound(self,binding,conversation_id,request_id,fingerprint,question,*,
                      requested_mode="Ask",file_selection=(),note_selection=(),answer_source="ollama-local"):
        """Trusted caller already holding the session admission lock."""
        result = self._repository.reserve_chat_job_fenced(
            binding, conversation_id, request_id, fingerprint, question,
            requested_mode=requested_mode,file_selection=file_selection,note_selection=note_selection,
            answer_source=answer_source)
        if result is None:
            return None
        snapshot,generation=result
        return ChatReservation(snapshot,_Reservation(self,binding,request_id,conversation_id,fingerprint,generation))

    def recover_bound(self,binding):
        """Trusted selectable host owns the exclusive native cluster lease."""
        return self._repository.interrupt_chat_jobs(binding)

    def read_job(self, token, proof, request_id):
        return self._session.run_bound(token,proof,lambda binding:self.read_bound(binding,request_id))

    def read_bound(self,binding,request_id):
        return self._repository.read_chat_job(binding,request_id)

    def read_fixture_receipt(self, token, proof, request_id):
        return self._session.run_bound(token,proof,lambda binding:self._repository.read_chat_result(binding,request_id))

    def _fence(self, reservation):
        if (type(reservation) is not ChatReservation or type(reservation._fence) is not _Reservation
                or reservation._fence.issuer is not self):
            raise PermissionError("CHAT_RESERVATION_DENIED")
        return reservation._fence

    def run_current(self,reservation,operation):
        fence=self._fence(reservation)
        return self._session.run_current_binding_write(fence.binding,operation)

    def _bound_fence(self,binding,reservation,request_id=None):
        fence=self._fence(reservation)
        if fence.binding is not binding or (request_id is not None and fence.request_id!=request_id):
            raise PermissionError("CHAT_RESERVATION_DENIED")
        return fence

    def finish_bound(self,binding,reservation,answer,updated_at,*,knowledge_citation=None,completion_status=""):
        fence=self._bound_fence(binding,reservation)
        return self._repository.finish_chat_job_fenced(binding,fence.request_id,fence.conversation_id,
            fence.fingerprint,fence.generation,answer,updated_at,knowledge_citation=knowledge_citation,
            completion_status=completion_status)

    def finish(self,reservation,answer,updated_at,*,knowledge_citation=None,completion_status=""):
        return self.run_current(reservation,lambda binding:
            self.finish_bound(binding,reservation,answer,updated_at,knowledge_citation=knowledge_citation,
                              completion_status=completion_status))

    def fail_bound(self,binding,reservation,error,*,request_id=None):
        fence=self._bound_fence(binding,reservation,request_id)
        return self._repository.fail_chat_job_fenced(binding,fence.request_id,fence.conversation_id,
            fence.fingerprint,fence.generation,error)

    def fail(self,reservation,error):
        return self.run_current(reservation,lambda binding:self.fail_bound(binding,reservation,error))
