# Dosya Yolu: REPO_ROOT/services/project_memory_membership.py
# Amac: Kalici proje uyeligi ve hafiza izin kapsam revizyonu
# Modul - Python Service | Domain
# Version: 0.1.0
# Aciklama: Uyeligi oturum kimligi ve veri paylasim onayindan ayirir
# Bagimli Oldugu Katman: Repository | Host

from dataclasses import dataclass, field
from typing import Protocol

from services.project_memory import validate_id, validate_revision

MAX_MEMBERSHIP_REVISION = 2**63 - 2


@dataclass(frozen=True)
class MemoryProjectMembership:
    project_id: str
    principal_id: str = field(repr=False)
    revision: int
    active: bool

    def __post_init__(self):
        validate_id(self.project_id)
        validate_id(self.principal_id)
        validate_revision(self.revision)
        if type(self.active) is not bool:
            raise ValueError('PROJECT_MEMORY_MEMBERSHIP_INVALID')


class MemoryMembershipRepository(Protocol):
    def get_memory_membership(self, project_id: str,
                              principal_id: str) -> MemoryProjectMembership | None: ...
    def set_memory_membership(self, membership: MemoryProjectMembership,
                              expected_revision: int | None) -> None: ...


class MemoryMembershipGuard:
    """Durable membership preflight; not session authentication or consent."""
    def __init__(self, repository: MemoryMembershipRepository):
        self._repository = repository

    # @dev-id NOVA10-PROJECTMEM-330
    # @purpose Reject absent, revoked or superseded project memberships.
    # @contract Never infer membership from goal ownership or an operator token.
    def allows(self, project_id: str, principal_id: str, revision: int) -> bool:
        try:
            validate_id(project_id)
            validate_id(principal_id)
            validate_revision(revision)
            row = self._repository.get_memory_membership(project_id, principal_id)
            return (isinstance(row, MemoryProjectMembership)
                    and row.project_id == project_id and row.principal_id == principal_id
                    and row.revision == revision and row.active is True)
        except (ValueError, TypeError, OSError):
            return False
