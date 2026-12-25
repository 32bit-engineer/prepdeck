import httpcore
import pytest

from api import netguard
from utils.errors import APIError


@pytest.mark.parametrize("url", [
    "http://models.example.com/v1", "https://127.0.0.1/v1", "https://localhost:8000", "https://169.254.169.254/latest",
    "https://10.0.0.5/v1", "https://[::1]/v1", "https://user:pw@example.com/v1", "https://[::ffff:10.0.0.1]/v1", "ftp://x.com",
])
def test_addresses_that_are_not_public_https_are_refused(url):
    with pytest.raises(APIError):
        netguard.check_url(url)


def test_a_public_address_is_accepted(monkeypatch):
    monkeypatch.setattr(netguard.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))])
    assert netguard.check_url("https://models.example.com/v1/") == "https://models.example.com/v1"


def test_a_name_that_resolves_inside_is_refused(monkeypatch):
    monkeypatch.setattr(netguard.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("192.168.1.9", 0))])
    with pytest.raises(APIError, match="private network"):
        netguard.check_url("https://sneaky.example.com")


def test_the_connection_goes_to_the_address_that_was_checked(monkeypatch):
    lookups, dialled, names = [], [], []

    class Stream(httpcore.MockStream):
        def start_tls(self, ssl_context, server_hostname=None, timeout=None):
            names.append(server_hostname)
            return self

    def lookup(host, *a, **k):  # public when it is checked, private for anybody who asks again
        lookups.append(host)
        return [(2, 1, 6, "", ("93.184.216.34" if len(lookups) == 1 else "192.168.1.9", 0))]

    def dial(self, host, port, **k):
        dialled.append(host)
        return Stream([b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"])

    monkeypatch.setattr(netguard.socket, "getaddrinfo", lookup)
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", dial)
    r = netguard.client(5).get("https://sneaky.example.com/v1")
    assert r.text == "ok" and dialled == ["93.184.216.34"] and lookups == names == ["sneaky.example.com"]
    assert r.request.headers["host"] == "sneaky.example.com"


def test_headers_are_limited():
    assert netguard.check_headers("api-key: abc\nX-Team: red") == {"api-key": "abc", "X-Team": "red"}
    for bad in ("Host: x", "Content-Length: 3", "no colon", "Proxy-Foo: 1", "X: a\x00b", "Bad Name: 1"):
        with pytest.raises(APIError):
            netguard.check_headers(bad)
    with pytest.raises(APIError):
        netguard.check_headers("\n".join(f"X-{i}: v" for i in range(9)))
