"""A user's own model server, reached safely.

On a site open to the public, "your own server" must not become a way to make this server call things only it can reach (its internal
network, cloud metadata, other containers). So the address must be https and resolve only to public IPs, every request is checked again
just before it is sent, redirects are never followed, and the headers a user may add are limited.
shortcut: the address is resolved once for the check and again by the connection, so a DNS answer that changes in between could slip through;
pin the resolved IP in the transport if that ever matters."""

import ipaddress
import re
import socket
from urllib.parse import urlsplit

import httpx

from utils.errors import APIError

MAX_HEADERS = 8
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,63}")
_BLOCKED = {"host", "content-length", "content-type", "transfer-encoding", "connection", "upgrade", "te", "trailer", "expect", "cookie", "set-cookie", "origin", "referer"}


def check_host(host: str) -> None:
    """Raise unless every address this name resolves to is a public one."""
    try:
        found = {a[4][0] for a in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except OSError:
        raise APIError(f"Could not find the server '{host}'. Check the address.")
    for text in found:
        ip = ipaddress.ip_address(text.split("%")[0])
        ip = ip.ipv4_mapped or ip if isinstance(ip, ipaddress.IPv6Address) else ip
        if not ip.is_global:
            raise APIError("That address points inside a private network, which this site cannot reach. Use a server with a public https address.")


def check_url(url: str) -> str:
    """The address, tidied, or an APIError saying what is wrong with it."""
    url = (url or "").strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment or len(url) > 300:
        raise APIError("The server address must be a plain https address, for example https://models.example.com/v1")
    try:
        parts.port
    except ValueError:
        raise APIError("The port in that address is not valid.")
    check_host(parts.hostname)
    return url


def check_headers(text: str) -> dict:
    """'Name: value' lines as a dict, limited to what a model server could need."""
    out = {}
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        name, sep, value = line.partition(":")
        name, value = name.strip(), value.strip()
        if not sep or not _NAME.fullmatch(name) or name.lower() in _BLOCKED or name.lower().startswith(("proxy-", "sec-")):
            raise APIError(f"'{line.strip()[:40]}' is not a header this site can send. Use one 'Name: value' per line.")
        if not value or len(value) > 400 or not value.isascii() or not value.isprintable():
            raise APIError(f"The value of {name} is empty, too long, or has characters a header cannot hold.")
        out[name] = value
    if len(out) > MAX_HEADERS:
        raise APIError(f"At most {MAX_HEADERS} extra headers.")
    return out


class _Guarded(httpx.HTTPTransport):
    def handle_request(self, request):
        check_host(request.url.host)  # again, at the moment of sending
        return super().handle_request(request)


def client(timeout) -> httpx.Client:
    """An HTTP client for a user's server: public addresses only, no redirects, no proxy settings from the environment."""
    return httpx.Client(transport=_Guarded(), follow_redirects=False, trust_env=False, timeout=timeout)
