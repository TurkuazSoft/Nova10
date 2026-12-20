# Dosya Yolu: REPO_ROOT/tools/workspace_memory_handoff.py
# Amac: Kanonik yerel web esleme oncesi acik hafiza onayi
# Modul - Python Tool
# Version: 0.2.0
# Aciklama: Sureli scope istegi; terminal onayi olmadan hafiza yetkisi yok
# Bagimli Oldugu Katman: Service | Host

import json
from typing import TextIO

from services.web_workspace_memory_access import WorkspaceMemoryGrant

MAX_GRANT_BYTES = 160_000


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
    optional = {"create_slots", "correct_ids", "forget_ids"}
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
        ids("create_slots"), ids("correct_ids"), ids("forget_ids"))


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
    print("Yalnızca yeni eşleştirme için yukarıdaki izinler. Onaylamak için EVET yaz: ",
          end="", file=output, flush=True)
    return source.readline(16).rstrip("\r\n") == "EVET"
