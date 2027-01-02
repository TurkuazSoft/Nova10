# Dosya Yolu: REPO_ROOT/tools/workspace_memory_handoff.py
# Amac: Kanonik yerel web esleme oncesi acik hafiza onayi
# Modul - Python Tool
# Version: 0.5.0
# Aciklama: Sureli scope istegi; terminal onayi olmadan hafiza yetkisi yok
# Bagimli Oldugu Katman: Service | Host

import json
from typing import Callable, TextIO

from services.web_workspace_memory_access import WorkspaceMemoryGrant
from services.local_memory_enrollment import EnrollmentPreview

MAX_GRANT_BYTES = 160_000


def confirm_portable_memory_storage(*, source: TextIO, output: TextIO, observe=None) -> bool:
    """Explicit local storage choice before composition; never a browser grant."""
    from services.project_memory_session import WindowsAccountObservation
    from tools.windows_memory_account import read_windows_account
    observe = read_windows_account if observe is None else observe
    if not source.isatty() or not output.isatty():
        return False
    before = observe()
    if not isinstance(before, WindowsAccountObservation):
        return False
    print("NOVA10 — İsteğe bağlı yerel hafıza", file=output)
    print("Yalnızca bu Windows hesabı için mevcut yerel hafıza deposu açılır. "
          "Veriler diskte kalır; herhangi bir kayıt, proje veya model izni verilmez. "
          "Sonraki adımlarda hesap ve proje kapsamını ayrıca onaylayacaksınız.", file=output)
    print("Depoyu açmak için EVET yaz: ", end="", file=output, flush=True)
    return source.readline(16) == "EVET\n" and observe() == before


def confirm_memory_enrollment(preview: EnrollmentPreview, *, source: TextIO, output: TextIO) -> bool:
    """Separate durable enrollment confirmation; this is not a browser grant."""
    if not source.isatty() or not output.isatty() or not isinstance(preview, EnrollmentPreview):
        return False
    print("NOVA10 — İlk yerel hafıza kurulumu", file=output)
    print(f"Yeni hafıza kimliği: {preview.principal_id}\nYeni boş proje: {preview.project_id}",
          file=output)
    print("Yalnızca şu anki Windows konsol hesabı için hafıza kaydı. "
          "Yönetici, çalışma, model veya tarayıcı izni vermez.", file=output)
    print("Kalıcı kaydı oluşturmak için EVET yaz: ", end="", file=output, flush=True)
    return source.readline(16).rstrip("\r\n") == "EVET"


def prepare_memory_scope(composition, mode: str, *, source: TextIO, output: TextIO,
                         is_stopping: Callable[[], bool]) -> WorkspaceMemoryGrant:
    """Canonical foreground handoff: enrollment never itself authorizes a pairing."""
    if not source.isatty() or not output.isatty() or is_stopping():
        raise PermissionError("WEB_MEMORY_CATALOG_DENIED")
    if mode == "enroll":
        if composition.workspace_memory_enrollment is None:
            raise PermissionError("PROJECT_MEMORY_ENROLLMENT_STORAGE_REQUIRED")
        result = composition.workspace_memory_enrollment.enroll(
            lambda preview: confirm_memory_enrollment(preview, source=source, output=output)
            and not is_stopping())
        print("Yerel hafıza kaydı oluşturuldu." if result == "created"
              else "Mevcut yerel hafıza kaydı korundu.", file=output, flush=True)
    if is_stopping():
        raise PermissionError("WEB_MEMORY_CATALOG_DENIED")
    return (select_memory_grant(composition.workspace_memory_catalog,
                                source=source, output=output)
            if mode in ("interactive", "enroll") else parse_memory_grant(mode))


def parse_memory_grant(raw: str) -> WorkspaceMemoryGrant:
    if type(raw) is not str or len(raw.encode("utf-8")) > MAX_GRANT_BYTES:
        raise ValueError("WEB_MEMORY_GRANT_INVALID")

    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("WEB_MEMORY_GRANT_INVALID")
        return fields

    fields = json.loads(raw, object_pairs_hook=unique)
    required = {"principal_id", "project_id", "membership_revision", "list_ids", "detail_ids"}
    optional = {"create_slots", "correct_ids", "forget_ids", "semantic_search"}
    if type(fields) is not dict or not required <= set(fields) <= required | optional:
        raise ValueError("WEB_MEMORY_GRANT_INVALID")

    def ids(key):
        values = fields.get(key, [])
        if (type(values) is not list or len(values) > 512
                or any(type(value) is not str for value in values)
                or len(set(values)) != len(values)):
            raise ValueError("WEB_MEMORY_GRANT_INVALID")
        return frozenset(values)

    return WorkspaceMemoryGrant(fields["principal_id"], fields["project_id"],
        fields["membership_revision"], ids("list_ids"), ids("detail_ids"),
        ids("create_slots"), ids("correct_ids"), ids("forget_ids"), fields.get("semantic_search", False))


# @dev-id NOVA10-WEB-006
# @contract An environment request is not approval. Exact read scope must be
# confirmed via the existing interactive local terminal before code issuance.
def confirm_memory_grant(request: WorkspaceMemoryGrant, *,
                         source: TextIO, output: TextIO) -> bool:
    if not source.isatty() or not output.isatty():
        return False
    print("NOVA10 — Yerel hafıza erişim izni", file=output)
    print(f"Kullanıcı: {request.principal_id}\nProje: {request.project_id}\n"
          f"Üyelik revizyonu: {request.membership_revision}", file=output)
    print("Liste izni: " + (", ".join(sorted(request.list_ids)) or "(boş)"), file=output)
    print("Detay izni: " + (", ".join(sorted(request.detail_ids)) or "(boş)"), file=output)
    print("Ekleme yuvaları: " + (", ".join(sorted(request.create_slots)) or "(boş)"), file=output)
    print("Düzenleme izni: " + (", ".join(sorted(request.correct_ids)) or "(boş)"), file=output)
    print("Unutturma izni: " + (", ".join(sorted(request.forget_ids)) or "(boş)"), file=output)
    print("Yerel anlamsal arama izni: " + ("var" if request.semantic_search else "yok"), file=output)
    print("Yalnızca yeni eşleştirme için yukarıdaki izinler. Onaylamak için EVET yaz: ",
          end="", file=output, flush=True)
    return source.readline(16).rstrip("\r\n") == "EVET"

def select_memory_grant(catalog, *, source: TextIO, output: TextIO) -> WorkspaceMemoryGrant:
    """Opt-in local selector; final explicit confirmation is still mandatory."""
    if catalog is None or not source.isatty() or not output.isatty():
        raise PermissionError("WEB_MEMORY_CATALOG_DENIED")
    projects = catalog.projects()
    if not projects.projects:
        raise PermissionError("WEB_MEMORY_CATALOG_DENIED")
    print(f"Kayıtlı kullanıcı: {projects.principal_id}", file=output)

    def ask(prompt, bound=4096):
        print(prompt, end="", file=output, flush=True)
        value = source.readline(bound + 1)
        if not value or len(value) > bound or not value.endswith("\n"):
            raise PermissionError("WEB_MEMORY_SELECTION_CANCELLED")
        return value.strip()

    for i, project in enumerate(projects.projects, 1):
        print(f"{i}. {project.project_id}", file=output)
    try:
        choice = int(ask("Proje numarası (0: iptal): ", 16))
        if not 1 <= choice <= len(projects.projects):
            raise ValueError()
    except ValueError:
        raise PermissionError("WEB_MEMORY_SELECTION_CANCELLED") from None
    member = projects.projects[choice - 1]
    records = catalog.records(member)
    for i, record in enumerate(records, 1):
        print(f"{i}. {record.kind.value} / {record.record_id} / r{record.revision}", file=output)

    def select(prompt, permitted):
        raw = ask(prompt)
        if not raw:
            return frozenset()
        if raw == "*":
            return permitted
        try:
            numbers = [int(item) for item in raw.split(",")]
            if len(numbers) != len(set(numbers)) or any(not 1 <= n <= len(records) for n in numbers):
                raise ValueError()
            ids = frozenset(records[n - 1].record_id for n in numbers)
            if not ids <= permitted:
                raise ValueError()
            return ids
        except ValueError:
            raise PermissionError("WEB_MEMORY_SELECTION_INVALID") from None

    if records:
        listed = select("Listeleme kayıt numaraları (virgülle, *: tümü, boş: yok): ", frozenset(r.record_id for r in records))
        detail = select("Detay kayıt numaraları (liste kapsamından, *: tümü, boş: yok): ", listed)
        correct = select("Düzenleme kayıt numaraları (detay kapsamından, *: tümü, boş: yok): ", detail)
        forget = select("Unutturma kayıt numaraları (detay kapsamından, *: tümü, boş: yok): ", detail)
    else:
        print("Proje henüz boş. Mevcut kayıt izinleri yok.", file=output)
        listed = detail = correct = forget = frozenset()
    raw_slots = ask("Yeni yuvalar (ör. user/tema,project/hedef; boş: yok): ")
    slots = frozenset(part.strip() for part in raw_slots.split(",")) if raw_slots else frozenset()
    semantic = ask("Yerel anlamsal arama izni (EVET veya boş: hayır): ", 16)
    if semantic not in ("", "EVET"):
        raise PermissionError("WEB_MEMORY_SELECTION_INVALID")
    try:
        return WorkspaceMemoryGrant(projects.principal_id, member.project_id, member.revision,
                                    listed, detail, slots, correct, forget, semantic == "EVET")
    except ValueError:
        raise PermissionError("WEB_MEMORY_SELECTION_INVALID") from None
