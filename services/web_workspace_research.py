# Dosya Yolu: REPO_ROOT/services/web_workspace_research.py
# Amac: Pairing oturumuna bagli, kullanici sorgulu web aramasi
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Sabit HTTPS saglayici, kaynaklar veri; model arac yetkisi yok
# Bagimli Oldugu Katman: Service | Workspace

import http.client
import json
import re
import socket
import ssl
from threading import Timer
from urllib.parse import urlsplit


HOST = "ollama.com"
PATH = "/api/web_search"
MAX_RESPONSE = 65536
MAX_RESULTS = 3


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


def _live_search(key, query):
    # Do not inherit proxies, permit redirects or accept a caller-supplied host.
    # TLS uses normal trust/hostname checks. Provider result URLs are never fetched.
    connection = http.client.HTTPSConnection(HOST,443,timeout=8,context=ssl.create_default_context())
    timer=None
    try:
        connection.connect()
        sock=connection.sock
        def abort():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer=Timer(8,abort)
        timer.daemon=True
        timer.start()
        payload=json.dumps({"query":query,"max_results":MAX_RESULTS},ensure_ascii=False).encode()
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
        if len(raw)>MAX_RESPONSE or key.encode() in raw:
            raise ResearchError("RESEARCH_RESPONSE_INVALID")
        out=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique)
        return out
    except ResearchError:
        raise
    except (OSError,ValueError,http.client.HTTPException,RecursionError):
        raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE") from None
    finally:
        if timer is not None:
            timer.cancel()
        connection.close()


class WorkspaceResearch:
    """Only user-configured and explicit search; no model invocation or persistence."""
    def __init__(self, transport=_live_search):
        self._transport=transport
        self._binding=None
        self._key=None

    def revoke(self):
        self._binding=None
        self._key=None

    def status(self,binding):
        if self._binding is not binding:
            self.revoke()
        return {"provider":"ollama-web-search","configured":self._key is not None}

    def configure(self,binding,fields):
        if binding is None or set(fields)!={"api_key","confirm"} or fields["confirm"] is not True:
            raise ValueError("RESEARCH_CONFIGURATION_INVALID")
        key=fields["api_key"]
        if type(key) is not str or not re.fullmatch(r"[!-~]{16,512}",key):
            raise ValueError("RESEARCH_CONFIGURATION_INVALID")
        self._binding=binding
        self._key=key
        return self.status(binding)

    def search(self,binding,fields):
        if not self.status(binding)["configured"]:
            raise PermissionError("RESEARCH_NOT_CONFIGURED")
        if set(fields)!={"query","confirm"} or fields["confirm"] is not True:
            raise ValueError("RESEARCH_QUERY_INVALID")
        query=fields["query"]
        key=self._key
        if key is None: raise PermissionError("RESEARCH_NOT_CONFIGURED")
        if (type(query) is not str or not query.strip() or query!=query.strip()
            or len(query.encode("utf-8"))>512 or re.search(r"[\x00-\x1f\x7f]",query)
            or key in query):
            raise ValueError("RESEARCH_QUERY_INVALID")
        try:
            rows=parse_results(self._transport(key,query))
            if self._binding is not binding or self._key!=key:
                raise PermissionError("RESEARCH_NOT_CONFIGURED")
            if any(key in field for row in rows for field in row.values()):
                raise ResearchError("RESEARCH_RESPONSE_INVALID")
        except (ValueError,UnicodeError,RecursionError):
            raise ResearchError("RESEARCH_RESPONSE_INVALID") from None
        return {"provider":"ollama-web-search","results":rows}
