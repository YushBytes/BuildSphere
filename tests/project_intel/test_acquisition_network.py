"""No network needed: verify destination policy and the exact pinned transport boundary."""

import time
from io import BytesIO

import pytest

from src.acquisition import network


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://user:password@example.com",
        "https://example.com:8443/",
        "https://example.com/#secret",
        "https://example.com/?token=secret",
        "https://example.com/a\nb",
    ],
)
def test_metadata_url_rejects_credentials_query_and_unsafe_forms(url):
    with pytest.raises(network.AcquisitionError):
        network.normalize_url(url)


class Response:
    def __init__(self, body=b"ok", status=200, headers=()):
        self.body, self.status, self.headers = BytesIO(body), status, headers

    def getheaders(self):
        return self.headers

    def read1(self, count):
        return self.body.read(count)


class Connection:
    def __init__(self, host, address, timeout):
        self.host, self.address, self.timeout = host, address, timeout
        self.sock, self.closed, self.requests = None, False, []
        self.response = Response()

    def request(self, method, path, headers):
        self.requests.append((method, path, headers))

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["169.254.169.254"],
        ["10.0.0.1"],
        ["192.168.1.2"],
        ["::1"],
        ["fc00::1"],
        ["93.184.216.34", "127.0.0.1"],
        ["0.0.0.0"],
        ["224.0.0.1"],
    ],
)
def test_every_dns_answer_must_be_public_before_any_connection(addresses):
    connections = []
    with pytest.raises(network.AcquisitionError, match="non-public"):
        network.get(
            "https://example.com/",
            resolver=lambda *_: addresses,
            connection_factory=lambda *args: connections.append(args),
        )
    assert connections == []


def fetch(response, **kwargs):
    connections = []

    def factory(*args):
        connection = Connection(*args)
        connection.response = response
        connections.append(connection)
        return connection

    result = network.get(
        "https://example.com/source", resolver=lambda *_: ["93.184.216.34"], connection_factory=factory, **kwargs
    )
    return result, connections


def test_pins_public_answer_and_discards_cookies_without_following_redirect():
    result, connections = fetch(
        Response(b"not read", 302, [("Location", "http://169.254.169.254/"), ("Set-Cookie", "session=private")])
    )
    assert result.status == 302 and result.body == b""
    assert "set-cookie" not in result.headers
    (connection,) = connections
    assert (connection.host, connection.address) == ("example.com", "93.184.216.34")
    assert len(connection.requests) == 1 and connection.closed
    assert connection.requests[0][2]["Accept-Encoding"] == "identity"


def test_exact_size_limit_is_accepted_and_one_more_byte_is_refused():
    result, _ = fetch(Response(b"1234"), max_bytes=4)
    assert result.body == b"1234"
    with pytest.raises(network.AcquisitionError) as error:
        fetch(Response(b"12345"), max_bytes=4)
    assert error.value.code == "DOWNLOAD_TOO_LARGE"


def test_http_compression_is_refused_before_decompression():
    with pytest.raises(network.AcquisitionError) as error:
        fetch(Response(b"compressed", headers=[("Content-Encoding", "gzip")]))
    assert error.value.code == "UNSUPPORTED_ENCODING"


def test_slow_response_hits_wall_clock_deadline():
    class SlowResponse(Response):
        def read1(self, count):
            time.sleep(0.06)
            return super().read1(count)

    with pytest.raises(network.AcquisitionError) as error:
        fetch(SlowResponse(b"body"), timeout=0.02)
    assert error.value.code == "NETWORK_TIMEOUT"


def test_tls_uses_the_validated_address_and_original_hostname(monkeypatch):
    calls = []

    class Socket:
        def do_handshake(self):
            calls.append("handshake")

    class Context:
        def wrap_socket(self, raw, **kwargs):
            calls.append((raw, kwargs))
            return Socket()

    monkeypatch.setattr(network.socket, "create_connection", lambda address, timeout: calls.append(address) or "raw")
    connection = network._PinnedConnection("example.com", "93.184.216.34", 1)
    connection._context = Context()
    connection.connect()
    assert calls == [
        ("93.184.216.34", 443),
        ("raw", {"server_hostname": "example.com", "do_handshake_on_connect": False}),
        "handshake",
    ]


def test_managed_github_token_never_reaches_the_archive_host():
    from src.project_intel.github import GitHubClient, parse_repository_url

    sha, token, seen = "a" * 40, "github_pat_" + "x" * 65, []

    def transport(url, headers, timeout):
        seen.append((url, headers))
        if "api.github.com" in url:
            return 302, {"location": f"https://codeload.github.com/acme/shop/legacy.tar.gz/{sha}"}, b""
        return 200, {}, b"archive"

    client = GitHubClient(token=token, allow_private=True, transport=transport)
    assert client.tarball(parse_repository_url("https://github.com/acme/shop"), sha, max_bytes=100) == b"archive"
    assert seen[0][1]["Authorization"] == f"Bearer {token}"
    assert "Authorization" not in seen[1][1] and token not in seen[1][0]


@pytest.mark.parametrize("suffix", ["/extra", "#fragment"])
def test_archive_redirect_must_match_the_exact_repository_and_commit_path(suffix):
    from src.project_intel.github import GitHubClient, GitHubError, parse_repository_url

    calls = []

    def transport(url, headers, timeout):
        calls.append(url)
        return 302, {"location": "https://codeload.github.com/acme/shop/legacy.tar.gz/" + "a" * 40 + suffix}, b""

    with pytest.raises(GitHubError) as error:
        GitHubClient(transport=transport).tarball(
            parse_repository_url("https://github.com/acme/shop"), "a" * 40, max_bytes=100
        )
    assert error.value.code == "REDIRECT_REFUSED" and len(calls) == 1
