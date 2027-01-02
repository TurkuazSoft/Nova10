# Dosya Yolu: REPO_ROOT/tools/workspace_task_handoff.py
# Amac: Yerel konsolda tek eslemelik salt okunur native gorev izni
# Modul - Python Tool | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Host
import json
from services.web_workspace_tasks import TaskReadGrant

def parse_task_grant(raw):
    def unique(pairs):
        fields=dict(pairs)
        if len(fields)!=len(pairs):
            raise ValueError("TASK_SCOPE_INVALID")
        return fields
    if type(raw) is not str or len(raw)>8192:
        raise ValueError("TASK_SCOPE_INVALID")
    fields=json.loads(raw,object_pairs_hook=unique)
    if type(fields) is not dict or set(fields)!={"principal_id","goal_ids"}:
        raise ValueError("TASK_SCOPE_INVALID")
    ids=fields["goal_ids"]
    if type(ids) is not list or len(ids)>32 or any(type(key) is not str for key in ids) or len(set(ids))!=len(ids):
        raise ValueError("TASK_SCOPE_INVALID")
    return TaskReadGrant(fields["principal_id"],frozenset(ids))

def confirm_task_grant(grant,*,source,output):
    if not isinstance(grant,TaskReadGrant) or not source.isatty() or not output.isatty():
        return False
    print("NOVA10 — Salt okunur motor görevi izni (tek eşleme)",file=output)
    print("Kullanıcı: "+grant.principal_id,file=output)
    print("Görevler: "+", ".join(sorted(grant.goal_ids)),file=output)
    print("Yürütme, yönetici veya başka görevlere erişim izni değildir. Onay için EVET yaz: ",
          file=output,end="",flush=True)
    return source.readline(16).rstrip("\r\n")=="EVET"
