# Dosya Yolu: REPO_ROOT/services/maintenance_model_advice.py
# Amac: Gozcu olcumlerinin yalniz yerel modelle sinirli onceliklendirilmesi
# Modul - Python Service | Version: 0.1.0
"""Trusted report input only; separate advisory provider, no public grant.

A model selects the highest-priority measured, existing finding code. Its
output is one enum value, never free text, a tool call, a command or permission.
The fixed Turkish recommendations remain the authoritative display strings.
No chat/project/system prompt/history, credentials, path or user identity.
"""
import json
import math
import re
from hashlib import sha256
from time import monotonic

from services.owner_maintenance import ADVICE,MaintenanceMetrics,MODEL_PHASES
from services.local_model_identity import model_identity,specialized_model
from services.web_workspace_ollama import LocalOllamaProvider,LocalModelError,_unique

INVALID="MAINTENANCE_ADVICE_INVALID"
REFUSED="MAINTENANCE_ADVICE_REFUSED"
MAX_SECONDS=60
SYSTEM=("You are Nova10's local maintenance advisor. Select the highest-priority supplied measured finding code. "
        "Use only the supplied numeric observations and codes. "
        "Return JSON with primary, exactly one supplied code. Do not invent facts or "
        "actions, include no other fields, explanations, URLs or commands. This is advice only.")


def _require(condition):
    if not condition:raise ValueError(INVALID)


def report_projection(report):
    """Validate the internal exact report, then construct a new allowlisted object."""
    _require(type(report) is dict and set(report)=={
        "schema","local_only","action_authority","external_reporting","model_advice","metrics","database",
        "engine","runtime_graph","findings","suggestions","report_status","fingerprint"})
    _require(report["schema"]=="nova10.owner-maintenance.v1" and report["local_only"] is True
             and report["action_authority"] is False and report["external_reporting"] is False
             and report["model_advice"]=="not_run" and report["runtime_graph"] is None)
    m=report["metrics"];findings=[]
    if m is None:findings.append("RESOURCE_UNAVAILABLE")
    else:
        _require(type(m) is dict and set(m)==set(MaintenanceMetrics.__dataclass_fields__))
        typed=MaintenanceMetrics(**m)
        if typed.ram_available_mib*100<typed.ram_total_mib*15:findings.append("RAM_LOW")
        if typed.disk_free_mib*100<typed.disk_total_mib*10:findings.append("DISK_LOW")
        if typed.cpu_percent>=90:findings.append("CPU_HIGH_SAMPLE")
        m={f:getattr(typed,f) for f in MaintenanceMetrics.__dataclass_fields__}
    db=report["database"]
    _require(type(db) is dict and set(db)=={"status","latency_ms"})
    status,latency=db["status"],db["latency_ms"]
    _require(status=="ready" and type(latency) is int and 0<=latency<=30000
             or status=="unavailable" and latency is None)
    if status=="unavailable":findings.append("DB_UNAVAILABLE")
    elif latency>250:findings.append("DB_LATENCY_HIGH")
    model=report["engine"]
    _require(type(model) is str and (model in MODEL_PHASES or model=="not_run"))
    if model=="unavailable":findings.append("ENGINE_UNAVAILABLE")
    findings=sorted(findings)
    fingerprint=sha256(json.dumps({"findings":findings,"database":status,"model":model,
                                  "graph":None},sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()
    _require(report["findings"]==findings and report["suggestions"]==[ADVICE[x] for x in findings]
             and report["report_status"]==("attention" if findings else "measured_ok")
             and report["fingerprint"]==fingerprint)
    return {"metrics":m,"database":{"status":status,"latency_ms":latency},"engine":model,"findings":findings}


def _validate_primary(output,codes):
    _require(type(output) is str and 1<=len(output.encode("utf-8"))<=2048)
    try:
        result=json.loads(output,object_pairs_hook=_unique)
    except (ValueError,RecursionError,UnicodeError):
        raise ValueError(INVALID) from None
    _require(type(result) is dict and set(result)=={"primary"} and type(result["primary"]) is str
             and result["primary"] in codes)
    return result["primary"]


# @dev-id NOVA10-MAINTENANCE-003
# @purpose Local exact-tag/digest-only measured-finding priority suggestions.
# @contract No auto-start, acquisition, tools, persistence, imported prompt,
# arbitrary model text, or remote fallback. The native host authorizes the
# operation separately and supplies the absolute monotonic deadline/guard.
class MaintenanceOllamaProvider(LocalOllamaProvider):
    def __init__(self,model,digest,*,guard,deadline,port=11434,bind_abort=None):
        now=monotonic()
        # Compare absolute times, not the rounded subtraction across a
        # binary exponent boundary. Exact server deadline remains unchanged.
        if (model_identity(model) is None or specialized_model(model) or type(digest) is not str
                or not re.fullmatch("[a-f0-9]{64}",digest) or not callable(guard)
                or type(deadline) not in (int,float) or not math.isfinite(deadline)
                or not now<deadline<=now+MAX_SECONDS
                or (bind_abort is not None and not callable(bind_abort))):
            raise PermissionError(REFUSED)
        self._deadline=deadline
        self._bind_abort=bind_abort
        super().__init__(model,expected_digest=digest,guard=guard,port=port)

    def _request(self,method,path,data=None,*,timeout=10,deadline=None):
        # Fixed inherited local transport and absolute bound for every request.
        if deadline is not None or (method,path) not in (("GET","/api/tags"),("POST","/api/show"),("POST","/api/chat")):
            raise PermissionError(REFUSED)
        return super()._request(method,path,data,timeout=timeout,deadline=self._deadline,bind_abort=self._bind_abort)

    def respond(self,*args,**kwargs):
        raise PermissionError(REFUSED)

    def respond_with_completion(self,*args,**kwargs):
        raise PermissionError(REFUSED)

    def rank(self,report):
        projected=report_projection(report);codes=projected["findings"]
        self._guard()
        if monotonic()>=self._deadline:raise PermissionError(REFUSED)
        if not codes:
            return {"status":"not_run","reason":"no_findings","priorities":[],"report_fingerprint":report["fingerprint"]}
        selected=self._installed()
        request={"model":self.model,"messages":[{"role":"system","content":SYSTEM},
            {"role":"user","content":json.dumps(projected,ensure_ascii=True,separators=(",",":"))}],
            "stream":False,"format":{"type":"object","properties":{"primary":{"type":"string","enum":codes}},
                "required":["primary"],"additionalProperties":False},
            "options":{"temperature":0,"num_predict":192},"truncate":False,"shift":False}
        # An advertised exact boolean switch is safe; inherited capability
        # checks remain local and digest-bound. Never feed user/custom prompts.
        if self._ask_thinking_control(selected) is False:request["think"]=False
        result=self._request("POST","/api/chat",request,timeout=MAX_SECONDS)
        message=result.get("message")
        if (model_identity(result.get("model"))!=model_identity(self.model) or result.get("done") is not True
                or result.get("done_reason")=="length" or type(message) is not dict or message.get("role")!="assistant"
                or message.get("tool_calls") or message.get("images")):
            raise LocalModelError(INVALID)
        primary=_validate_primary(message.get("content"),codes)
        order=[primary,*[code for code in codes if code!=primary]]
        if self._installed()!=selected:raise LocalModelError("MODEL_NOT_INSTALLED")
        self._guard()
        if monotonic()>=self._deadline:raise PermissionError(REFUSED)
        return {"status":"prioritized","model":self.model,"primary":primary,"priorities":[{"code":x,"suggestion":ADVICE[x]} for x in order],
                "report_fingerprint":report["fingerprint"]}
