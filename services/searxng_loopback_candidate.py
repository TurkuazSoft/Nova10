# Dosya Yolu: REPO_ROOT/services/searxng_loopback_candidate.py
# Amac: Sabit loopback SearXNG arama adaptoru, product admission yok.
# Modul - Python Service | BURAK DEV STANDARD
"""Data-only local provider candidate, not a controller or an admin policy.

The caller will have to bind this to an explicitly authorized local instance,
current user request and revocation lifecycle. No arbitrary URL or proxy.
"""
import http.client
import io
import json
import re
import socket
from urllib.parse import urlencode

from services.web_workspace_research import (
    MAX_RESPONSE, MAX_RESULTS, ResearchError, _public_link, _snippet, _unique,
)

LOOPBACK = "127.0.0.1"
SEARCH_PATH = "/search"
MAX_PROVIDER_ROWS = 64


def validate_port(port):
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("RESEARCH_CONFIGURATION_INVALID")
    return port


def _parse(raw):
    try:
        if len(raw) > MAX_RESPONSE:
            raise ValueError("response size")
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        if type(payload) is not dict or type(payload.get("results")) is not list:
            raise ValueError("response shape")
        rows = payload["results"]
        if len(rows) > MAX_PROVIDER_ROWS:
            raise ValueError("too many rows")
        result, seen = [], set()
        for row in rows:
            if type(row) is not dict:
                continue
            try:
                link = _public_link(row.get("url"))
                title = _snippet(row.get("title"), 160)
                snippet = _snippet(row.get("content"), 640)
            except (ValueError, UnicodeError):
                continue
            if link in seen:
                continue
            seen.add(link)
            result.append({"title": title, "url": link, "snippet": snippet})
            if len(result) == MAX_RESULTS:
                break
        return result
    except (ValueError, UnicodeError, RecursionError):
        raise ResearchError("RESEARCH_RESPONSE_INVALID") from None



# @dev-id NOVA10-RESEARCH-105
# @purpose Bound every blocking response read to the actual revocable job.
# @reason Windows cross-thread shutdown may not interrupt a makefile recv.
# @contract Same already verified socket; no reconnect, polling cannot extend deadline.
class _RevocableRead(io.RawIOBase):
    def __init__(self, sock, job):
        self.sock, self.job = sock, job

    def readable(self):
        return True

    def readinto(self, target):
        while True:
            self.job.check()
            self.sock.settimeout(min(0.1, self.job.remaining()))
            try:
                count=self.sock.recv_into(target)
            except (TimeoutError, BlockingIOError):
                # A Windows per-read timeout can arrive before monotonic expiry.
                # Recheck cancellation/deadline instead of classifying it as I/O failure.
                continue
            self.job.check()
            return count


class _ResponseSocket:
    """HTTPResponse borrows the original socket; the connection owns its close."""
    def __init__(self,sock,job):
        self.sock,self.job=sock,job

    def makefile(self,mode):
        if mode!="rb":
            raise ValueError("RESEARCH_RESPONSE_INVALID")
        return io.BufferedReader(_RevocableRead(self.sock,self.job))

def search_local(port, query, job, *, peer=None):
    """Submit the one user-approved query through a fixed local HTTP endpoint.

    The supplied job is the existing revocable _Search lifecycle. The instance
    itself may forward the query to its configured upstream search engines.
    """
    port = validate_port(port)
    if (type(query) is not str or not query.strip() or query != query.strip()
            or len(query.encode("utf-8")) > 512
            or re.search(r"[\x00-\x1f\x7f]", query)):
        raise ValueError("RESEARCH_QUERY_INVALID")
    job.check()
    if peer is not None:
        peer.check_listener()
    connection = http.client.HTTPConnection(LOOPBACK, port, timeout=job.remaining())
    response = None
    try:
        connection.connect()
        sock = connection.sock
        if sock is None or sock.getpeername()[:2] != (LOOPBACK, port):
            raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE")

        def abort():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except (OSError, AttributeError):
                pass

        job.bind_abort(abort)
        job.check()
        # Never permit a second connection after the native peer was checked.
        connection.auto_open = 0
        if peer is not None:
            peer.bind_peer(sock, job)
        body = urlencode({"q": query, "format": "json"}).encode("ascii")
        job.check()
        if peer is not None:
            peer.check()
        sock.settimeout(job.remaining())
        connection.request("POST", SEARCH_PATH, body=body, headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json", "Accept-Encoding": "identity", "Connection": "close",
        })
        # Do not use socket.makefile's effectively uncancellable receive on
        # Windows. Keep stdlib HTTP framing, but bound every raw read.
        response = http.client.HTTPResponse(_ResponseSocket(sock,job),method="POST")
        response.begin()
        if response.status in (401, 403):
            raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE")
        if response.status == 429:
            raise ResearchError("RESEARCH_RATE_LIMIT")
        if response.status != 200:
            # Redirects are not followed. No returned citation is opened.
            raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE")
        content_type = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
        if (content_type != "application/json"
                or response.getheader("Content-Encoding", "identity").lower() != "identity"):
            raise ResearchError("RESEARCH_RESPONSE_INVALID")
        length = response.getheader("Content-Length")
        if length is not None and (not length.isdecimal() or len(length) > 8
                                   or int(length) > MAX_RESPONSE):
            raise ResearchError("RESEARCH_RESPONSE_INVALID")
        raw = response.read(MAX_RESPONSE + 1)
        job.check()
        if length is not None and len(raw) != int(length):
            raise ResearchError("RESEARCH_RESPONSE_INVALID")
        result = _parse(raw)
        if peer is not None:
            peer.check()
        job.check()
        return result
    except (ResearchError, PermissionError):
        raise
    except (OSError, ValueError, http.client.HTTPException, RecursionError):
        job.check()
        raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE") from None
    finally:
        if response is not None:
            response.close()
        job.bind_abort(None)
        connection.close()
