# Dosya Yolu: REPO_ROOT/services/research_page_preview.py
# Amac: Secili web kaynagini sinirli ve salt metin olarak oku.
# Modul - Python Service | BURAK DEV STANDARD
# Bagimli Oldugu Katman: Workspace research session
"""Explicit selected-citation transport; never a general browser or URL tool."""
import hashlib
import http.client
import ipaddress
import io
import re
import socket
import ssl
from html.parser import HTMLParser
from urllib.parse import urlsplit

from services.web_workspace_research import ResearchError, _public_link
from services.searxng_loopback_candidate import _RevocableRead

MAX_BODY = 128 * 1024
MAX_WIRE = MAX_BODY + 32 * 1024
MAX_TEXT = 2048


def preview_link(url):
    # Initial scope: ASCII HTTPS host/path without credentials, query or
    # fragment. Query-bearing links may contain secrets; do not fetch them.
    try:
        parsed = urlsplit(_public_link(url))
        if (parsed.query or parsed.fragment or '?' in url or '#' in url or
                not url.isascii() or not re.fullmatch(r"/[!-~]*", parsed.path or "/")):
            raise ValueError
        return parsed
    except (ValueError, UnicodeError):
        raise ResearchError("RESEARCH_PAGE_DENIED") from None


def _public_ipv4(address):
    ip = ipaddress.IPv4Address(address)
    return ip.is_global and not any(ip in block for block in (ipaddress.IPv4Network("192.0.0.0/24"),ipaddress.IPv4Network("192.88.99.0/24"))) and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback or ip.is_link_local)


# @dev-id NOVA10-RESEARCH-106
# @purpose Resolve once, reject private/mixed DNS and pin the numeric peer.
# @reason DNS rebinding, proxy and redirect must not expand citation authority.
# @contract IPv4-only public HTTPS; no fallback, ambient proxy or second lookup.
def _resolve(host, job):
    job.check()
    rows = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
    job.check()
    if not rows or len(rows)>32:
        raise ResearchError("RESEARCH_PAGE_DENIED")
    addresses = []
    for family, kind, protocol, _, peer in rows:
        if (family != socket.AF_INET or kind != socket.SOCK_STREAM or protocol != socket.IPPROTO_TCP
                or len(peer)!=2 or peer[1]!=443 or not _public_ipv4(peer[0])):
            raise ResearchError("RESEARCH_PAGE_DENIED")
        addresses.append(peer[0])
    return sorted(set(addresses))[0]


class _BoundedRead(_RevocableRead):
    def __init__(self, sock, job):
        super().__init__(sock, job)
        self.budget = MAX_WIRE

    def readinto(self, target):
        if not self.budget:
            raise ResearchError("RESEARCH_PAGE_DENIED")
        count = super().readinto(memoryview(target)[:self.budget])
        self.budget -= count
        return count


class _PageSocket:
    def __init__(self, sock, job):
        self.sock, self.job = sock, job

    def makefile(self, mode):
        if mode != "rb":
            raise ValueError
        return io.BufferedReader(_BoundedRead(self.sock, self.job))


class _VisibleText(HTMLParser):
    _skip = {"script", "style", "template", "noscript", "svg", "iframe", "object", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.block = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self._skip:
            self.block.append(tag)

    def handle_endtag(self, tag):
        if self.block and tag == self.block[-1]:
            self.block.pop()

    def handle_data(self, data):
        if not self.block:
            self.parts.append(data)


def _text(raw, media):
    value = raw.decode("utf-8", "strict")
    if media == "text/html":
        parser = _VisibleText()
        parser.feed(value)
        parser.close()
        value = " ".join(parser.parts)
    value = " ".join(value.split())
    value = "".join(c for c in value if c.isprintable())
    value = value.encode("utf-8")[:MAX_TEXT].decode("utf-8", "ignore")
    if not value:
        raise ResearchError("RESEARCH_PAGE_DENIED")
    return value


def read_page(url, job):
    """One bounded GET, certificate hostname verification and passive text."""
    parsed = preview_link(url)
    host = parsed.hostname
    raw_sock = tls = response = None
    def abort():
        try:
            (tls or raw_sock).shutdown(socket.SHUT_RDWR)
        except (OSError, AttributeError):
            pass
    try:
        address = _resolve(host, job)
        raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
        job.bind_abort(abort)
        job.check()
        raw_sock.settimeout(job.remaining())
        raw_sock.connect((address,443))
        if raw_sock.getpeername() != (address,443):
            raise ResearchError("RESEARCH_PAGE_DENIED")
        job.check()
        raw_sock.settimeout(job.remaining())
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        tls = context.wrap_socket(raw_sock, server_hostname=host)
        job.bind_abort(abort)
        job.check()
        # No cookies, referer, user data, credentials, proxy, compression or redirects.
        request = (f"GET {parsed.path or '/'} HTTP/1.1\r\nHost: {host}\r\n"
                   "Accept: text/html, text/plain\r\nAccept-Encoding: identity\r\n"
                   "Connection: close\r\nUser-Agent: Nova10-SourcePreview/1\r\n\r\n").encode("ascii")
        tls.settimeout(job.remaining())
        tls.sendall(request)
        response = http.client.HTTPResponse(_PageSocket(tls, job), method="GET")
        response.begin()
        if response.status != 200:
            raise ResearchError("RESEARCH_PAGE_DENIED")
        def singleton(name, default=None):
            values = response.headers.get_all(name, [])
            if len(values)>1:
                raise ResearchError("RESEARCH_PAGE_DENIED")
            return values[0].lower().strip() if values else default
        content_type = singleton("Content-Type", "")
        if not re.fullmatch(r"text/(html|plain)(?:\s*;\s*charset\s*=\s*(?:utf-8|us-ascii|\"utf-8\"|\"us-ascii\"))?",content_type):
            raise ResearchError("RESEARCH_PAGE_DENIED")
        if singleton("Content-Encoding", "identity") != "identity" or singleton("Content-Disposition") is not None:
            raise ResearchError("RESEARCH_PAGE_DENIED")
        length = singleton("Content-Length")
        transfer = singleton("Transfer-Encoding")
        if transfer not in (None,"chunked") or (transfer and length is not None):
            raise ResearchError("RESEARCH_PAGE_DENIED")
        if length is not None and (not re.fullmatch(r"[0-9]{1,6}",length) or int(length)>MAX_BODY):
            raise ResearchError("RESEARCH_PAGE_DENIED")
        raw = response.read(MAX_BODY+1)
        job.check()
        if len(raw)>MAX_BODY or (length is not None and len(raw)!=int(length)):
            raise ResearchError("RESEARCH_PAGE_DENIED")
        return {"url":url,"text":_text(raw,content_type.split(';')[0].strip()),"sha256":hashlib.sha256(raw).hexdigest()}
    except (PermissionError, ResearchError):
        raise
    except (OSError, ValueError, UnicodeError, http.client.HTTPException, RecursionError):
        job.check()
        raise ResearchError("RESEARCH_PAGE_DENIED") from None
    finally:
        if response is not None:
            response.close()
        if tls is not None:
            tls.close()
        if raw_sock is not None:
            raw_sock.close()
        job.bind_abort(None)
