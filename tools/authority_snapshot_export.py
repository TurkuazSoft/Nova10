# Dosya Yolu: REPO_ROOT/tools/authority_snapshot_export.py
# Amac: Mevcut SQLite scope snapshot'ini native operator sorgusuna aktarmak
# Modul - Python
# Version: 0.1.4
# Aciklama: Tek yonlu sinirli binary projection; execution yetkisi degildir
# Bagimli Oldugu Katman: Tool | Repository

from datetime import datetime, timezone
import struct

from repositories.sqlite_action_authority_repository import ActionAuthoritySnapshot

MAGIC = b"N10AS5"
MAX_BYTES = 65536
MAX_SCOPE_ITEMS = 64
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def encode_snapshot(snapshot: ActionAuthoritySnapshot) -> bytes:
    data = bytearray(MAGIC)

    def add(raw: bytes) -> None:
        if len(data) + len(raw) > MAX_BYTES:
            raise ValueError("NOVA10_AUTHORITY_SNAPSHOT_TOO_LARGE")
        data.extend(raw)

    def number(value: int) -> None:
        add(struct.pack(">I", value))

    def revision(value: int) -> None:
        if type(value) is not int or value < 1:
            raise ValueError("NOVA10_AUTHORITY_REVISION_INVALID")
        add(struct.pack(">Q", value))

    def string(value: str) -> None:
        raw = value.encode("utf-8")
        number(len(raw))
        add(raw)

    def timestamp(value: datetime) -> None:
        if value.utcoffset() is None:
            raise ValueError("NOVA10_AUTHORITY_TIMESTAMP_INVALID")
        delta = value - EPOCH
        micros = (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds
        add(struct.pack(">Q", micros))

    def scope(values: frozenset[str]) -> None:
        if len(values) > MAX_SCOPE_ITEMS:
            raise ValueError("NOVA10_AUTHORITY_SCOPE_TOO_LARGE")
        number(len(values))
        for value in sorted(values):
            string(value)

    for value in (
        snapshot.action_id, snapshot.goal_id, snapshot.envelope_id,
        snapshot.envelope_status, snapshot.capability, snapshot.resource,
    ):
        string(value)
    number(snapshot.risk_level)
    number(snapshot.risk_ceiling)
    number(snapshot.active_envelope_count)
    timestamp(snapshot.issued_at)
    timestamp(snapshot.expires_at)
    scope(snapshot.capabilities)
    scope(snapshot.resources)
    revision(snapshot.action_revision)
    revision(snapshot.goal_revision)
    string(snapshot.action_state)
    number(int(snapshot.lease_owner is not None))
    number(int(isinstance(snapshot.lease_owner, str) and bool(snapshot.lease_owner.strip())))
    number(int(snapshot.lease_expires_at is not None))
    if snapshot.lease_expires_at is not None:
        timestamp(snapshot.lease_expires_at)
    string(snapshot.goal_state)
    count = snapshot.assignment_count
    assignment = snapshot.assignment
    if type(count) is not int or count not in (0, 1, 2) or (count == 1) != (assignment is not None):
        raise ValueError("NOVA10_AUTHORITY_ASSIGNMENT_INVALID")
    number(count)
    if assignment is not None:
        for value in (assignment.envelope_id, assignment.state):
            string(value)
        timestamp(assignment.expires_at)
        string(assignment.worker_state)
        string(assignment.desired_state)
        for flag in (
            assignment.worker_identity_present, assignment.claim_owner_matches,
            assignment.resource_links_match, assignment.resource_required,
            assignment.scheduler_links_match,
        ):
            if type(flag) is not bool:
                raise ValueError("NOVA10_AUTHORITY_ASSIGNMENT_INVALID")
            number(int(flag))
        number(int(assignment.resource_expires_at is not None))
        if assignment.resource_expires_at is not None:
            timestamp(assignment.resource_expires_at)
    string(snapshot.plan_observation.value)
    string(snapshot.native_session_observation.value)
    return bytes(data)


def export_snapshot(action_id: str) -> bytes:
    from repositories.sqlite_action_authority_repository import SqliteActionAuthorityRepository
    from services.bootstrap_config_service import BootstrapConfigService
    from tools.application_paths import default_config_directory, resolve_runtime_path
    from tools.yaml_config_loader import YamlConfigLoader

    config_directory = default_config_directory()
    config = BootstrapConfigService(YamlConfigLoader()).load(config_directory)
    database_path = resolve_runtime_path(config_directory, config.sqlite.database_path)
    snapshot = SqliteActionAuthorityRepository(
        database_path, config.sqlite.busy_timeout_ms,
    ).get_snapshot(action_id)
    if snapshot is None:
        raise ValueError("NOVA10_AUTHORITY_SNAPSHOT_NOT_FOUND")
    return encode_snapshot(snapshot)
