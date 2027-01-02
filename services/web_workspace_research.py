# Dosya Yolu: REPO_ROOT/services/web_workspace_research.py
# Amac: Pairing oturumuna bagli, kullanici sorgulu web aramasi
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Sabit HTTPS saglayici, kaynaklar veri; model arac yetkisi yok
# Bagimli Oldugu Katman: Service | Workspace

import http.client
import json
import re
import secrets
import socket
import ssl
from threading import Event, Lock, Thread, Timer
from time import monotonic
from urllib.parse import urlsplit


HOST = "ollama.com"
PATH = "/api/web_search"
MAX_RESPONSE = 65536
MAX_RESULTS = 3
SEARCH_SECONDS = 8


class ResearchError(RuntimeError):
    pass


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("RESEARCH_RESPONSE_INVALID")
    return value


def _public_link(value):
    # Display-only HTTPS citations. Never fetch, resolve, or follow returned URLs.
    if type(value) is not str or len(value.encode()) > 1024 or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        raise ValueError("RESEARCH_LINK_INVALID")
    parsed = urlsplit(value)
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None,443)
            or not re.fullmatch(r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z][a-zA-Z0-9-]{1,62}",host)
            or host.lower().endswith((".local",".localhost",".internal",".lan",".test",".invalid",".home",".onion"))):
        raise ValueError("RESEARCH_LINK_INVALID")
    return value


def _snippet(value, limit):
    if type(value) is not str or not value.strip() or "\x00" in value:
        raise ValueError("RESEARCH_RESPONSE_INVALID")
    raw=value.strip().encode("utf-8")
    return raw[:limit].decode("utf-8","ignore")


def parse_results(data):
    if type(data) is not dict or set(data) != {"results"}:
        raise ValueError("RESEARCH_RESPONSE_INVALID")
    rows = data["results"]
    if rows is None:
        return []
    if type(rows) is not list or len(rows) > MAX_RESULTS:
        raise ValueError("RESEARCH_RESPONSE_INVALID")
    result=[]
    seen=set()
    for row in rows:
        if type(row) is not dict or set(row) != {"title","url","content"}:
            raise ValueError("RESEARCH_RESPONSE_INVALID")
        try:
            link=_public_link(row["url"])
            title=_snippet(row["title"],160)
            snippet=_snippet(row["content"],640)
        except (ValueError,UnicodeError):
            # Unsafe or incomplete results never become clickable citations.
            continue
        if link in seen:
            continue
        seen.add(link)
        result.append({"title":title,"url":link,"snippet":snippet})
    return result


class _Search:
    """One ephemeral request, never an authority token or a persisted job."""
    def __init__(self, binding, epoch, timeout, *, session_deadline=None, owner_guard=None):
        self.binding, self.epoch = binding, epoch
        self.owner_guard = owner_guard
        deadline = monotonic() + timeout
        self.session_limited = session_deadline is not None and session_deadline <= deadline
        self.deadline = session_deadline if self.session_limited else deadline
        self.done = Event()
        self.cancelled = Event()
        self._lock = Lock()
        self._abort = None
        self.result = self.error = None

    def remaining(self):
        return max(0, self.deadline - monotonic())

    def check(self, *, check_owner=True):
        if check_owner and self.owner_guard is not None:
            self.owner_guard(self.binding)
        if self.cancelled.is_set():
            raise PermissionError("RESEARCH_NOT_CONFIGURED")
        if not self.remaining():
            if self.session_limited:
                raise PermissionError("RESEARCH_NOT_CONFIGURED")
            raise ResearchError("RESEARCH_TIMEOUT")

    def bind_abort(self, abort):
        # Socket abort must never block the session lock, and must work even if
        # revocation won during DNS/TLS. DNS itself cannot be interrupted by
        # socket.shutdown; that worker remains occupied until it returns.
        with self._lock:
            self._abort = abort
            cancelled = self.cancelled.is_set()
        if cancelled and abort is not None:
            abort()

    def cancel(self):
        with self._lock:
            self.cancelled.set()
            self.result = self.error = None
            abort = self._abort
            self.done.set()
        if abort is not None:
            abort()

    def publish(self, result=None, error=None):
        with self._lock:
            if not self.cancelled.is_set():
                self.result, self.error = result, error
            self.done.set()


def _live_search(key, query, job=None):
    # Fixed HTTPS host; no proxies, redirects or returned URL fetch.
    # The caller-visible deadline includes DNS, connect, TLS and response.
    job = job or _Search(None, None, SEARCH_SECONDS)
    job.check()
    connection = http.client.HTTPSConnection(HOST,443,timeout=job.remaining(),context=ssl.create_default_context())
    timer=None
    try:
        connection.connect()
        sock=connection.sock
        def abort():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except (OSError, AttributeError):
                pass
        job.bind_abort(abort)
        job.check()  # never send a credential/query after a late cancelled connect
        timer=Timer(job.remaining(),abort)
        timer.daemon=True
        timer.start()
        payload=json.dumps({"query":query,"max_results":MAX_RESULTS},ensure_ascii=False).encode()
        job.check()
        connection.request("POST",PATH,body=payload,headers={
            "Authorization":"Bearer "+key,"Content-Type":"application/json","Accept":"application/json","Connection":"close"})
        response=connection.getresponse()
        if response.status in (401,403):
            raise ResearchError("RESEARCH_CREDENTIAL_DENIED")
        if response.status==429:
            raise ResearchError("RESEARCH_RATE_LIMIT")
        if response.status!=200:
            raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE")
        raw=response.read(MAX_RESPONSE+1)
        job.check()
        if len(raw)>MAX_RESPONSE or key.encode() in raw:
            raise ResearchError("RESEARCH_RESPONSE_INVALID")
        return json.loads(raw.decode("utf-8"),object_pairs_hook=_unique)
    except (ResearchError, PermissionError):
        raise
    except (OSError,ValueError,http.client.HTTPException,RecursionError):
        job.check()
        raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE") from None
    finally:
        if timer is not None:
            timer.cancel()
        job.bind_abort(None)
        connection.close()


class WorkspaceResearch:
    """Short authenticated admission and disclosure; no network under session lock."""
    def __init__(self, transport=None, *, timeout=SEARCH_SECONDS, admitted_local_port=None, local_only=False, admitted_local_peer=None):
        # Only trusted host construction may supply a pre-admitted local
        # provider. HTTP fields cannot select a port or enable this option.
        if admitted_local_peer is not None:
            from tools.windows_research_listener import WindowsResearchListener
            if (type(admitted_local_peer) is not WindowsResearchListener or
                    admitted_local_port is not None or not local_only):
                raise ValueError("RESEARCH_CONFIGURATION_INVALID")
            admitted_local_port=admitted_local_peer.port
        if admitted_local_port is not None:
            from services.searxng_loopback_candidate import validate_port
            admitted_local_port = validate_port(admitted_local_port)
        if type(local_only) is not bool or local_only and (admitted_local_port is None or transport is not None):
            raise ValueError("RESEARCH_CONFIGURATION_INVALID")
        self._local_only = local_only
        self._local_port = admitted_local_port
        self._local_peer = admitted_local_peer
        # Only local-aware clients receive this non-authorizing, ephemeral
        # selection revision. Legacy Ollama-only HTTP shape is unchanged.
        self._versioned_selection = admitted_local_port is not None
        self._selection_revision = 0
        self._provider = None
        self._transport=transport  # two-argument synthetic transport contract
        self._timeout=timeout
        self._lock=Lock()
        self._binding=None
        self._key=None
        self._epoch=object()
        self._job=self._worker=None
        self._page_receipt=None
        self._page_rows=()

    def _invalidate(self):
        self._page_receipt=None
        self._page_rows=()
        self._epoch=object()
        self._selection_revision+=1
        if self._job is not None:
            self._job.cancel()

    @property
    def local_only(self):
        return self._local_only

    def revoke_binding(self,binding):
        """Do not clear a newer owner's configuration on a stale request."""
        with self._lock:
            if binding is None or self._binding is not binding:
                return
            self._invalidate()
            self._binding=self._key=self._provider=None

    def revoke(self):
        with self._lock:
            self._invalidate()
            self._binding=None
            self._key=None
            self._provider=None

    def withdraw_local_provider(self):
        """Trusted host only; no web route, no enabling or port mutation."""
        with self._lock:
            self._withdraw_local_locked()

    def _withdraw_local_locked(self):
        self._local_port=None
        if self._provider=="searxng-local":
            self._invalidate()
            self._binding=self._key=self._provider=None

    # @dev-id NOVA10-RESEARCH-103
    # @purpose Withdraw a lost local provider before it can be offered or selected.
    # @reason A stale enabled provider misleads a new owner and permits futile requests.
    # @contract Read-only native metadata; no search, connect or re-admission.
    def _refresh_local_locked(self):
        if self._local_port is not None and self._local_peer is not None:
            try:
                self._local_peer.check_listener()
            except PermissionError:
                self._withdraw_local_locked()

    def _status(self,binding):
        configured=(binding is not None and self._binding is binding and self._provider is not None)
        state={"provider":self._provider if configured else ("searxng-local" if self._local_only else "ollama-web-search"),"configured":configured}
        if self._local_only:
            state["available_providers"]=["searxng-local"] if self._local_port is not None else []
        elif self._local_port is not None:
            state["available_providers"]=["ollama-web-search","searxng-local"]
        if self._versioned_selection:
            state["selection_revision"]=self._selection_revision
        return state

    def status(self,binding):
        with self._lock:
            self._refresh_local_locked()
            return self._status(binding)

    def configure(self,binding,fields):
        if binding is None or type(fields) is not dict or fields.get("confirm") is not True:
            raise ValueError("RESEARCH_CONFIGURATION_INVALID")
        if set(fields)=={"api_key","confirm"} and not self._local_only:
            provider="ollama-web-search"
            key=fields["api_key"]
            if type(key) is not str or not re.fullmatch(r"[!-~]{16,512}",key):
                raise ValueError("RESEARCH_CONFIGURATION_INVALID")
        elif fields=={"provider":"searxng-local","confirm":True}:
            provider="searxng-local"
            key=None
        else:
            raise ValueError("RESEARCH_CONFIGURATION_INVALID")
        with self._lock:
            if provider=="searxng-local":
                self._refresh_local_locked()
            if provider=="searxng-local" and self._local_port is None:
                raise PermissionError("RESEARCH_NOT_CONFIGURED")
            self._invalidate()  # provider switching and same-provider selection revoke old jobs
            self._binding=binding
            self._provider=provider
            self._key=key
            return self._status(binding)

    def admit(self,binding,fields,*,session_deadline=None,owner_guard=None):
        if self._local_only and owner_guard is None:
            raise PermissionError("RESEARCH_NOT_CONFIGURED")
        with self._lock:
            self._refresh_local_locked()
            if binding is None or self._binding is not binding or self._provider is None:
                raise PermissionError("RESEARCH_NOT_CONFIGURED")
            if set(fields)!={"query","confirm"} or fields["confirm"] is not True:
                raise ValueError("RESEARCH_QUERY_INVALID")
            query,key=fields["query"],self._key
            provider,port=self._provider,self._local_port
            if (type(query) is not str or not query.strip() or query!=query.strip()
                or len(query.encode("utf-8"))>512 or re.search(r"[\x00-\x1f\x7f]",query)
                or (key is not None and key in query)):
                raise ValueError("RESEARCH_QUERY_INVALID")
            # A timed-out DNS call is quarantined, not replaced by more workers.
            if self._worker is not None and self._worker.is_alive():
                raise ResearchError("RESEARCH_BUSY")
            if self._job is not None and not self._job.cancelled.is_set():
                raise ResearchError("RESEARCH_BUSY")
            self._page_receipt=None
            self._page_rows=()
            job=_Search(binding,self._epoch,self._timeout,session_deadline=session_deadline,owner_guard=owner_guard)
            job.kind="search"
            # Admission already ran under the session lock; the guard runs
            # only on the worker / waiter outside this lock.
            job.check(check_owner=False)
            self._job=job
            self._worker=Thread(target=self._run,args=(job,provider,key,port,query),
                                daemon=True,name="nova10-research")
            try:
                self._worker.start()
            except RuntimeError:
                self._job=self._worker=None
                raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE") from None
            return job

    # @dev-id NOVA10-RESEARCH-107
    # @purpose Read only one selected result from the latest live local-aware search.
    # @contract Same authenticated session, exact receipt/index and explicit consent;
    # no supplied URL, no stored content, one shared revocable worker.
    def admit_page(self,binding,fields,*,session_deadline=None,owner_guard=None):
        if self._local_only and owner_guard is None:
            raise PermissionError("RESEARCH_NOT_CONFIGURED")
        with self._lock:
            self._refresh_local_locked()
            if (not self._versioned_selection or binding is None or self._binding is not binding
                    or self._provider is None or self._page_receipt is None):
                raise PermissionError("RESEARCH_NOT_CONFIGURED")
            if (set(fields)!={"receipt","index","confirm"} or fields["confirm"] is not True
                    or type(fields["receipt"]) is not str or fields["receipt"]!=self._page_receipt
                    or type(fields["index"]) is not int or not 0<=fields["index"]<len(self._page_rows)):
                raise ValueError("RESEARCH_QUERY_INVALID")
            if self._worker is not None and self._worker.is_alive() or self._job is not None and not self._job.cancelled.is_set():
                raise ResearchError("RESEARCH_BUSY")
            from services.research_page_preview import preview_link
            url=self._page_rows[fields["index"]]
            preview_link(url)
            job=_Search(binding,self._epoch,self._timeout,session_deadline=session_deadline,owner_guard=owner_guard)
            job.kind="page"
            job.check(check_owner=False)
            self._job=job
            self._worker=Thread(target=self._run_page,args=(job,url),daemon=True,name="nova10-research-page")
            try:
                self._worker.start()
            except RuntimeError:
                self._job=self._worker=None
                raise ResearchError("RESEARCH_PAGE_DENIED") from None
            return job

    def _run_page(self,job,url):
        try:
            from services.research_page_preview import read_page
            job.check()
            if self._local_peer is not None:
                self._local_peer.check()
            value=read_page(url,job)
            job.check()
            job.publish(result={"page":value})
        except PermissionError:
            job.publish(error="RESEARCH_REVOKED")
        except ResearchError as exc:
            job.publish(error="RESEARCH_TIMEOUT" if str(exc)=="RESEARCH_TIMEOUT" else "RESEARCH_PAGE_DENIED")
        except Exception:
            job.publish(error="RESEARCH_PAGE_DENIED")

    def _run(self,job,provider,key,port,query):
        try:
            job.check()
            if provider=="searxng-local":
                # Local adapter is only reachable through the admitted host
                # policy, never from request fields or provider metadata.
                from services.searxng_loopback_candidate import search_local
                rows=search_local(port,query,job,peer=self._local_peer) if self._local_peer is not None else search_local(port,query,job)
            else:
                raw=(_live_search(key,query,job) if self._transport is None
                     else self._transport(key,query))
                job.check()
                rows=parse_results(raw)
                if any(key in field for row in rows for field in row.values()):
                    raise ResearchError("RESEARCH_RESPONSE_INVALID")
            job.check()
            job.publish(result={"provider":provider,"results":rows})
        except PermissionError:
            if provider=="searxng-local" and self._local_peer is not None:
                # A canceled request alone need not disable an intact lease.
                # Physical owner or listener custody loss does.
                try:
                    self._local_peer.check_listener()
                except PermissionError:
                    self.withdraw_local_provider()
            job.publish(error="RESEARCH_REVOKED")
        except ResearchError as exc:
            code=str(exc)
            job.publish(error=code if code in {
                "RESEARCH_TIMEOUT","RESEARCH_CREDENTIAL_DENIED","RESEARCH_RATE_LIMIT",
                "RESEARCH_PROVIDER_UNAVAILABLE","RESEARCH_RESPONSE_INVALID"
            } else "RESEARCH_PROVIDER_UNAVAILABLE")
        except (ValueError,UnicodeError,RecursionError):
            job.publish(error="RESEARCH_RESPONSE_INVALID")
        except Exception:
            job.publish(error="RESEARCH_PROVIDER_UNAVAILABLE")

    def wait(self,job):
        # Do not wait under the session lock. Revocation wakes even a blocked DNS
        # or provider call. It cannot subsequently disclose a result.
        # Event.wait may return False before monotonic reaches the deadline
        # (notably on Windows timer boundaries). Never classify it as expiry
        # until the same clock is rechecked. Keep the original absolute bound.
        while not job.done.is_set():
            remaining=job.remaining()
            if not remaining:
                break
            if job.done.wait(min(0.1,remaining) if job.owner_guard is not None else remaining):
                break
            if job.owner_guard is not None and job.remaining():
                job.owner_guard(job.binding)
        if job.owner_guard is not None:
            job.owner_guard(job.binding)
        if not job.done.is_set() or (job.session_limited and not job.remaining()):
            job.cancel()
            if job.session_limited:
                # Clear only this expired configuration, not a replacement
                # session that may have won the concurrent admission race.
                with self._lock:
                    if self._job is job and self._binding is job.binding and self._epoch is job.epoch:
                        self._invalidate()
                        self._binding=self._key=self._provider=None
                raise PermissionError("RESEARCH_NOT_CONFIGURED")
            raise ResearchError("RESEARCH_TIMEOUT")

    def finish(self,binding,job):
        with self._lock:
            if (self._job is not job or job.binding is not binding or self._binding is not binding
                    or self._epoch is not job.epoch or self._provider is None or job.cancelled.is_set()):
                raise PermissionError("RESEARCH_NOT_CONFIGURED")
            if not job.done.is_set():
                raise ResearchError("RESEARCH_BUSY")
            self._job=None
            if not job.remaining():
                raise ResearchError("RESEARCH_TIMEOUT")
            if job.error is not None:
                if job.error=="RESEARCH_REVOKED":
                    raise PermissionError("RESEARCH_NOT_CONFIGURED")
                raise ResearchError(job.error)
            if job.result is None:
                raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE")
            if self._provider=="searxng-local" and self._local_peer is not None:
                try:
                    self._local_peer.check()
                except PermissionError:
                    self._local_port=None
                    self._invalidate()
                    self._binding=self._key=self._provider=None
                    raise PermissionError("RESEARCH_NOT_CONFIGURED") from None
            if self._versioned_selection:
                if job.kind=="search":
                    self._page_rows=tuple(row["url"] for row in job.result["results"])
                    self._page_receipt=secrets.token_urlsafe(24)
                    return {**job.result,"selection_revision":self._selection_revision,"preview_receipt":self._page_receipt}
                return {**job.result,"selection_revision":self._selection_revision}
            return job.result
