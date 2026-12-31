# Dosya Yolu: REPO_ROOT/repositories/postgresql_workspace_data_port.py
# Amac: PostgreSQL veri portu icin tek istekli native owner scope
# Modul - Python Repository | BURAK DEV STANDARD
"""QA-only adapter for the synchronous data port, never the full product port.

Trusted in-process routing chooses read/write and an operation. No HTTP
owner identifier, arbitrary method name, startup or model authority.
Never cache or expose this scope, or nest the workspace session lock.
Each supported request performs at most one repository operation.
"""
from threading import get_ident
from typing import Callable, TypeVar

from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from repositories.workspace_repository import WorkspaceDataRepository
from services.web_workspace_session import WorkspaceSession

T = TypeVar("T")


class _RequestDataPort:
    def __init__(self, repository, binding, write):
        self.__repository = repository
        self.__binding = binding
        self.__write = write
        self.__thread = get_ident()
        self.__used = False

    def _close(self):
        self.__binding = self.__repository = None

    def __call(self, method, write, *args, **kwargs):
        if (self.__binding is None or self.__used or self.__thread != get_ident()
                or write != self.__write):
            raise PermissionError("WORKSPACE_DATA_SCOPE_DENIED")
        self.__used = True
        return method(self.__repository, self.__binding, *args, **kwargs)

    def read_settings(self):
        return self.__call(PostgreSQLWorkspacePreferences.read_settings, False)

    def patch_settings(self, patch):
        return self.__call(PostgreSQLWorkspacePreferences.patch_settings, True, patch)

    def list_projects(self):
        return self.__call(PostgreSQLWorkspacePreferences.list_projects, False)

    def create_project(self, record):
        return self.__call(PostgreSQLWorkspacePreferences.create_project, True, record)

    def patch_project(self, identifier, patch):
        return self.__call(PostgreSQLWorkspacePreferences.patch_project, True, identifier, patch)

    def delete_project(self, identifier):
        return self.__call(PostgreSQLWorkspacePreferences.delete_project, True, identifier)

    def list_conversations(self):
        return self.__call(PostgreSQLWorkspacePreferences.list_conversations, False)

    def create_conversation(self, record):
        return self.__call(PostgreSQLWorkspacePreferences.create_conversation, True, record)

    def fork_conversation(self, source_id, new_id, kind, index, expected_count, updated_at):
        return self.__call(PostgreSQLWorkspacePreferences.fork_conversation, True, source_id, new_id, kind, index, expected_count, updated_at)

    def read_conversation(self, identifier):
        return self.__call(PostgreSQLWorkspacePreferences.read_conversation, False, identifier)

    def patch_conversation(self, identifier, patch):
        return self.__call(PostgreSQLWorkspacePreferences.patch_conversation, True, identifier, patch)

    def delete_conversation(self, identifier):
        return self.__call(PostgreSQLWorkspacePreferences.delete_conversation, True, identifier)

    def list_templates(self):
        return self.__call(PostgreSQLWorkspacePreferences.list_templates, False)

    def save_template(self, key, title, shortcut, body, updated_at, *, create):
        return self.__call(PostgreSQLWorkspacePreferences.save_template, True, key, title, shortcut, body, updated_at, create=create)

    def delete_template(self, key):
        return self.__call(PostgreSQLWorkspacePreferences.delete_template, True, key)

    def list_notes(self, project):
        return self.__call(PostgreSQLWorkspacePreferences.list_notes, False, project)

    def read_note(self, project, key):
        return self.__call(PostgreSQLWorkspacePreferences.read_note, False, project, key)

    def save_note(self, project, key, title, body, updated, *, create, expected_sha=None):
        return self.__call(PostgreSQLWorkspacePreferences.save_note, True, project, key, title, body, updated,
                          create=create, expected_sha=expected_sha)

    def delete_note(self, project, key, expected_sha):
        return self.__call(PostgreSQLWorkspacePreferences.delete_note, True, project, key, expected_sha)

    def save_summary(self, target, summary, source, updated, expected_sha=None):
        return self.__call(PostgreSQLWorkspacePreferences.save_summary, True, target, summary, source, updated, expected_sha=expected_sha)

    def list_files(self, project_id):
        return self.__call(PostgreSQLWorkspacePreferences.list_files, False, project_id)

    def create_file(self, identifier, project_id, name, content, created_at):
        return self.__call(PostgreSQLWorkspacePreferences.create_file, True, identifier, project_id, name, content, created_at)

    def read_file(self, project_id, identifier):
        return self.__call(PostgreSQLWorkspacePreferences.read_file, False, project_id, identifier)

    def delete_file(self, project_id, identifier):
        return self.__call(PostgreSQLWorkspacePreferences.delete_file, True, project_id, identifier)

    def list_work_jobs(self):
        return self.__call(PostgreSQLWorkspacePreferences.list_work_jobs, False)

    def read_work_job(self, request_id):
        return self.__call(PostgreSQLWorkspacePreferences.read_work_job, False, request_id)

    def search_messages(self, query, project_id):
        return self.__call(PostgreSQLWorkspacePreferences.search_messages, False, query, project_id)


def run_data_request(session: WorkspaceSession, repository: PostgreSQLWorkspacePreferences,
                     token, proof, operation: Callable[[WorkspaceDataRepository], T], *, write=False) -> T:
    """Trusted QA route; use the existing session and native admission checks.

    The callback is synchronous and must only invoke one repository method.
    No new authority is granted by constructing a port. Failed/expired
    read has no result; the PG repository rechecks owner before commit.
    A successful write is not reclassified by an after-commit session check.
    """
    if type(write) is not bool:
        raise ValueError("WORKSPACE_DATA_SCOPE_INVALID")

    def scoped(binding):
        port = _RequestDataPort(repository, binding, write)
        try:
            return operation(port)
        finally:
            port._close()

    run = session.run_bound_write if write else session.run_bound
    return run(token, proof, scoped)
