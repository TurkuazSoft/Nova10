# Dosya Yolu: REPO_ROOT/tools/workspace_skill_handoff.py
# Amac: Host onayli tek AURA oturum kapsami, native authority degil.
# Modul - Python Tool | Version: 0.1.0
import json
from services.web_workspace_skills import SkillScopeGrant

def parse_skill_grant(raw):
    if type(raw) is not str or len(raw)>1024:
        raise ValueError("SKILL_SCOPE_INVALID")
    def unique(pairs):
        result=dict(pairs)
        if len(result)!=len(pairs):raise ValueError("SKILL_SCOPE_INVALID")
        return result
    fields=json.loads(raw,object_pairs_hook=unique)
    if type(fields) is not dict or set(fields)!={"principal_id","capability_id"}:
        raise ValueError("SKILL_SCOPE_INVALID")
    return SkillScopeGrant(fields["principal_id"],fields["capability_id"])

def confirm_skill_grant(grant,*,source,output):
    if not isinstance(grant,SkillScopeGrant) or not source.isatty() or not output.isatty():
        return False
    print("NOVA10 — Tek eşleme için beceri kapsamı",file=output)
    print("Kullanıcı: "+grant.principal_id+" | Beceri: "+grant.capability_id,file=output)
    print("Yalnız bu oturumda seçme/kaldırma izni. Eklenti kurulumu, başlatma veya yürütme yetkisi değildir. Onay için EVET yaz: ",
        file=output,end="",flush=True)
    return source.readline(16).rstrip("\r\n")=="EVET"
