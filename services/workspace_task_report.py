# Dosya Yolu: REPO_ROOT/services/workspace_task_report.py
# Amac: Salt okunur plan ve denetlenmis motor kaydi raporu
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Task
import hashlib
import json
from services.work_draft import canonical_draft


def _envelope(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
    if len(raw)>262144:
        raise ValueError("TASK_REPORT_TOO_LARGE")
    return {"artifact_json":raw.decode("utf-8"),"sha256":hashlib.sha256(raw).hexdigest()}


def plan_report(task):
    if (task["status"]!="completed" or task.get("draft") is None or task.get("error") is not None
            or type(task.get("completed_at")) is not str or not task["completed_at"]):
        raise ValueError("WORK_REPORT_UNAVAILABLE")
    draft=json.loads(canonical_draft(json.dumps(task["draft"],ensure_ascii=False)))
    return _envelope({"schema":"nova10.work-plan-report.v1","kind":"work-plan-draft",
        "execution_allowed":False,"approval_available":False,"execution_verified":False,
        "request_id":task["request_id"],"conversation_id":task["conversation_id"],
        "completed_at":task["completed_at"],"draft":draft})


def trace_report(goal):
    # Only the already authorized detail projection; no raw action inputs,
    # principal identity, worker process token or results.
    fields=("id","title","state","updated_at","error","registered_actions","succeeded_actions","history_truncated")
    safe={k:goal[k] for k in fields}
    safe["history"]=[{k:row[k] for k in ("sequence","state","attempts","error","updated_at")} for row in goal["history"]]
    safe["scheduler"]=({k:goal["scheduler"][k] for k in ("state","error","updated_at")} if goal["scheduler"] is not None else None)
    return _envelope({"schema":"nova10.native-task-trace.v1","kind":"native-task-observation",
        "execution_allowed":False,"approval_available":False,"execution_verified":False,
        "observed_registry_only":True,"goal":safe})
