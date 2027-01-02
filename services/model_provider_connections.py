# Dosya Yolu: REPO_ROOT/services/model_provider_connections.py
# Amac: Bagimsiz oturumluk HF Hub ve inference baglantisi, erisim on kontrolu
# Modul - Python Service
# Version: 0.1.0
# Aciklama: TLS sabit hedef, credential metadata ve gated weight HEAD; model calistirma yok
# Bagimli Oldugu Katman: Service | Controller
import http.client
import json
import re
import socket
import ssl
from threading import Lock, Timer

from services.hf_model_manifest import BY_REPO, SNAPSHOTS

HOST = "huggingface.co"
WHOAMI = "/api/whoami-v2"
MAX_RESPONSE = 262144
PROVIDERS = ("hf-hub", "hf-inference")
AUTH_STATES = ("not_checked", "verified", "denied", "scope_denied", "unavailable", "rate_limited")
ACCESS_STATES = ("not_checked", "authorized", "denied", "auth_denied", "unavailable", "rate_limited", "identity_mismatch")


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("PROVIDER_RESPONSE_INVALID")
    return data


def _status_code(status, *, auth):
    if status == 401:
        return "denied" if auth else "auth_denied"
    if status == 403:
        return "denied"
    if status == 429:
        return "rate_limited"
    return "unavailable"


def _request(key, *, snapshot=None):
    """Fixed origin; no redirect following, file body or inference request."""
    method, path = "GET", WHOAMI
    if snapshot is not None:
        if BY_REPO.get(snapshot.repo) is not snapshot:
            raise ValueError("PROVIDER_MODEL_INVALID")
        method = "HEAD"
        path = f"/{snapshot.repo}/resolve/{snapshot.revision}/{snapshot.probe.name}"
    connection = http.client.HTTPSConnection(HOST,443,timeout=8,context=ssl.create_default_context())
    timer = None
    try:
        connection.connect()
        sock = connection.sock
        def abort():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = Timer(8,abort)
        timer.daemon = True
        timer.start()
        connection.request(method,path,headers={
            "Authorization":"Bearer "+key, "Accept":"application/json",
            "Accept-Encoding":"identity", "Connection":"close"})
        response = connection.getresponse()
        if snapshot is not None:
            if response.status not in (200,302,303,307,308):
                # HF uses 401 GatedRepo for missing license/repo access as well.
                if response.status in (401,403) and response.getheader("X-Error-Code") == "GatedRepo":
                    return "denied"
                return _status_code(response.status,auth=False)
            # HF resolve exposes commit and linked object metadata before CDN
            # redirect. Do not follow it or transfer Authorization to a CDN.
            # A bare redirect/login page or missing identity does not prove access.
            commit = response.getheader("X-Repo-Commit")
            digest = response.getheader("X-Linked-Etag") or response.getheader("ETag")
            size = response.getheader("X-Linked-Size") or response.getheader("Content-Length")
            if (commit != snapshot.revision or digest not in (snapshot.probe.digest, '"'+snapshot.probe.digest+'"')
                    or size != str(snapshot.probe.bytes)):
                return "identity_mismatch"
            return "authorized"
        if response.status != 200:
            return _status_code(response.status,auth=True)
        raw = response.read(MAX_RESPONSE+1)
        if len(raw)>MAX_RESPONSE or key.encode() in raw:
            return "unavailable"
        data = json.loads(raw.decode("utf-8"),object_pairs_hook=_unique)
        # Provider may include account metadata. It is never retained or returned.
        if not isinstance(data,dict) or data.get("type")!="user":
            return "unavailable"
        auth = data.get("auth")
        access = auth.get("accessToken") if isinstance(auth,dict) else None
        if not isinstance(access,dict):
            return "unavailable"
        role = access.get("role")
        if role == "write":
            return "scope_denied"
        # Fine-grained token permissions are not asserted by whoami alone.
        # Exact repository access is independently checked with a weight HEAD.
        return "verified" if role in ("read","fineGrained") else "scope_denied"
    except (OSError,ValueError,http.client.HTTPException,RecursionError):
        return "unavailable"
    finally:
        if timer is not None:
            timer.cancel()
        connection.close()


class ModelProviderConnections:
    """Session-local, non-authoritative external model account settings."""
    def __init__(self, transport=_request, *, downloads=None, converter=None):
        self._transport = transport
        self._downloads = downloads
        self._converter = converter
        self._lock = Lock()
        self._binding = None
        self._keys = {}
        self._auth = {}
        self._access = {}

    def download_busy(self):
        if self._converter is not None and self._converter.busy():return True
        job=self._downloads.status() if self._downloads is not None else None
        return job is not None and job["phase"] in ("downloading","importing")

    def import_busy(self):
        job=self._downloads.status() if self._downloads is not None else None
        return job is not None and job["phase"]=="importing"

    def revoke(self):
        with self._lock:
            self._clear(None)

    def _clear(self, binding):
        if self._converter is not None:self._converter.cancel()
        if self._downloads is not None:
            self._downloads.cancel()
        self._binding = binding
        self._keys.clear()
        self._auth.clear()
        self._access.clear()

    def _admit(self, binding):
        if binding is None:
            raise PermissionError("PROVIDER_NOT_ADMITTED")
        if self._binding is not binding:
            self._clear(binding)

    def _view(self):
        return {
            "connections":[{"id":provider,"configured":provider in self._keys,
                            "authentication":self._auth.get(provider,"not_checked")}
                           for provider in PROVIDERS],
            "hub_models":[{"id":snapshot.repo,"revision":snapshot.revision,
                           "size_bytes":snapshot.size_bytes,
                           "file_count":len(snapshot.files),
                           "access":self._access.get(snapshot.repo,"not_checked"),
                           "local":self._downloads.local_status(snapshot) if self._downloads is not None else {"state":"absent","present_bytes":0}}
                          for snapshot in SNAPSHOTS],
            "download_available":self._downloads is not None, "inference_available":False,
            "import_available":self._downloads.import_available() if self._downloads is not None else False,
            "download_job":self._downloads.status() if self._downloads is not None else None,
            "converter":self._converter.status() if self._converter is not None else None,
        }

    def status(self,binding):
        with self._lock:
            self._admit(binding)
            return self._view()

    @staticmethod
    def _provider(fields, expected):
        if set(fields)!=expected or fields.get("confirm") is not True or fields.get("provider") not in PROVIDERS:
            raise ValueError("PROVIDER_CONFIGURATION_INVALID")
        return fields["provider"]

    def configure(self,binding,fields):
        provider = self._provider(fields,{"provider","confirm","api_key"})
        key = fields["api_key"]
        if type(key) is not str or not re.fullmatch(r"hf_[A-Za-z0-9_-]{16,509}",key):
            raise ValueError("PROVIDER_CONFIGURATION_INVALID")
        with self._lock:
            self._admit(binding)
            self._keys[provider] = key
            self._auth.pop(provider,None)
            if provider == "hf-hub":
                if self._downloads is not None:
                    self._downloads.cancel()
                self._access.clear()
            return self._view()

    def remove(self,binding,fields):
        provider = self._provider(fields,{"provider","confirm"})
        with self._lock:
            self._admit(binding)
            self._keys.pop(provider,None)
            self._auth.pop(provider,None)
            if provider == "hf-hub":
                if self._downloads is not None:
                    self._downloads.cancel()
                self._access.clear()
            return self._view()

    def check(self,binding,fields):
        provider = self._provider(fields,{"provider","confirm"})
        with self._lock:
            self._admit(binding)
            key = self._keys.get(provider)
        if key is None:
            raise PermissionError("PROVIDER_NOT_CONFIGURED")
        result = self._transport(key)
        if result not in AUTH_STATES:
            result = "unavailable"
        with self._lock:
            if self._binding is not binding or self._keys.get(provider) is not key:
                raise PermissionError("PROVIDER_NOT_CONFIGURED")
            self._auth[provider] = result
            if provider == "hf-hub":
                if self._downloads is not None:
                    self._downloads.cancel()
                self._access.clear()
            return self._view()

    def access(self,binding,fields):
        provider = self._provider(fields,{"provider","confirm","model"})
        model = fields["model"]
        if provider != "hf-hub" or type(model) is not str or model not in BY_REPO:
            raise ValueError("PROVIDER_MODEL_INVALID")
        with self._lock:
            self._admit(binding)
            key = self._keys.get(provider)
            if self._auth.get(provider) != "verified" or key is None:
                raise PermissionError("PROVIDER_AUTH_REQUIRED")
        result = self._transport(key,snapshot=BY_REPO[model])
        if result not in ACCESS_STATES:
            result = "unavailable"
        with self._lock:
            if self._binding is not binding or self._keys.get(provider) is not key:
                raise PermissionError("PROVIDER_NOT_CONFIGURED")
            if result == "auth_denied":
                self._auth[provider] = "denied"
                self._access.clear()
            self._access[model] = result
            return self._view()

    def download(self,binding,fields):
        provider = self._provider(fields,{"provider","confirm","model"})
        model = fields["model"]
        if provider != "hf-hub" or type(model) is not str or model not in BY_REPO:
            raise ValueError("PROVIDER_MODEL_INVALID")
        with self._lock:
            self._admit(binding)
            key = self._keys.get(provider)
            if (self._downloads is None or key is None or self._auth.get(provider) != "verified"
                    or self._access.get(model) != "authorized"):
                raise PermissionError("PROVIDER_DOWNLOAD_DENIED")
            if self._converter is not None and self._converter.busy():raise PermissionError("CONVERTER_BUSY")
            self._downloads.start(key,BY_REPO[model])
            return self._view()

    def cancel(self,binding,fields):
        provider = self._provider(fields,{"provider","confirm"})
        with self._lock:
            self._admit(binding)
            if provider != "hf-hub" or self._downloads is None:
                raise PermissionError("PROVIDER_DOWNLOAD_DENIED")
            self._downloads.cancel()
            return self._view()

    def import_model(self,binding,fields):
        provider=self._provider(fields,{"provider","confirm","model"})
        model=fields["model"]
        if provider!="hf-hub" or type(model) is not str or model not in BY_REPO:
            raise ValueError("PROVIDER_MODEL_INVALID")
        with self._lock:
            self._admit(binding)
            if self._downloads is None or not self._downloads.import_available():
                raise PermissionError("PROVIDER_IMPORT_DENIED")
            if self._converter is not None and self._converter.busy():
                raise PermissionError("CONVERTER_BUSY")
            if self._downloads.local_status(BY_REPO[model])["state"]!="present_unverified":
                raise PermissionError("PROVIDER_IMPORT_SNAPSHOT_MISSING")
            self._downloads.start_import(BY_REPO[model])
            return self._view()

    def prepare_converter(self,binding,fields):
        provider=self._provider(fields,{"provider","confirm"})
        with self._lock:
            self._admit(binding)
            if provider!="hf-hub" or self._converter is None:
                raise PermissionError("CONVERTER_DENIED")
            job=self._downloads.status() if self._downloads is not None else None
            if job and job["phase"] in ("downloading","importing"):
                raise PermissionError("SNAPSHOT_BUSY")
            self._converter.start()
            return self._view()

    def cancel_converter(self,binding,fields):
        provider=self._provider(fields,{"provider","confirm"})
        with self._lock:
            self._admit(binding)
            if provider!="hf-hub" or self._converter is None:
                raise PermissionError("CONVERTER_DENIED")
            self._converter.cancel()
            return self._view()
