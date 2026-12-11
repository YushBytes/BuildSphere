"""Public HTTPS-only, DNS-pinned, bounded GET. Never follows redirects or uses ambient proxies."""

import http.client
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from threading import BoundedSemaphore, Timer
from urllib.parse import quote, urlsplit, urlunsplit

from src.delivery.health import HealthError, Resolver, system_resolver, validate_url

_DNS_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="source-dns")
_DNS_SLOTS = BoundedSemaphore(4)


def _bounded_resolver(host: str, port: int) -> list[str]:
    if not _DNS_SLOTS.acquire(blocking=False):
        raise AcquisitionError("DNS_BUSY", "Source DNS validation is busy. Try again shortly.")
    future = _DNS_POOL.submit(system_resolver, host, port)
    future.add_done_callback(lambda _: _DNS_SLOTS.release())
    try:
        return future.result(timeout=5)
    except FutureTimeout:
        raise AcquisitionError("DNS_TIMEOUT", "Source DNS validation exceeded its deadline.") from None


class AcquisitionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Document:
    status: int
    content_type: str
    body: bytes
    headers: dict[str, str]


def normalize_url(url: str) -> str:
    if len(url) > 300 or any(ord(char) < 33 or ord(char) == 127 for char in url):
        raise AcquisitionError("INVALID_URL", "Use a bounded HTTPS URL without spaces or control characters.")
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").encode("idna").decode().lower()
        if (
            parsed.scheme != "https"
            or not host
            or parsed.username
            or parsed.password
            or parsed.fragment
            or parsed.port not in (None, 443)
        ):
            raise ValueError()
        if parsed.query:
            raise AcquisitionError(
                "QUERY_NOT_ALLOWED", "Use a public metadata URL without query credentials or parameters."
            )
        normalized = urlunsplit(("https", host, quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~"), "", ""))
        if len(normalized) > 300:
            raise AcquisitionError("INVALID_URL", "The normalized source URL exceeds 300 characters.")
        return normalized
    except (ValueError, UnicodeError):
        raise AcquisitionError(
            "INVALID_URL", "Use a public HTTPS hostname on port 443 without credentials or fragments."
        ) from None


class _PinnedConnection(http.client.HTTPSConnection):
    _context: ssl.SSLContext

    def __init__(self, host: str, address: str, timeout: float):
        super().__init__(host, port=443, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self) -> None:
        raw = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host, do_handshake_on_connect=False)
            self.sock.do_handshake()
        except BaseException:
            raw.close()
            raise


def get(
    url: str,
    *,
    max_bytes: int = 1024 * 1024,
    timeout: float = 15.0,
    headers: dict[str, str] | None = None,
    resolver: Resolver = system_resolver,
    connection_factory=_PinnedConnection,
    allow_query: bool = False,
) -> Document:
    if not allow_query:
        url = normalize_url(url)
    try:
        host = urlsplit(url).hostname or ""
        host, port, path, addresses = validate_url(
            url, [host], _bounded_resolver if resolver is system_resolver else resolver
        )
        if port != 443 or any(ord(char) < 33 for char in path):
            raise AcquisitionError("INVALID_URL", "Only public HTTPS metadata is supported.")
    except (HealthError, ValueError) as exc:
        raise AcquisitionError(
            "NETWORK_DESTINATION_REFUSED", "The destination is invalid or resolves to a non-public network."
        ) from exc
    connection = connection_factory(host, addresses[0], timeout)
    expires = time.monotonic() + timeout

    def abort() -> None:
        if connection.sock:
            try:
                connection.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        connection.close()

    timer = Timer(timeout, abort)
    timer.daemon = True
    timer.start()
    try:
        connection.request(
            "GET",
            path,
            headers={"User-Agent": "BuildSphere-SourceAcquisition", "Accept-Encoding": "identity", **(headers or {})},
        )
        response = connection.getresponse()
        metadata = {
            key.lower(): value
            for key, value in response.getheaders()
            if key.lower()
            in {
                "content-type",
                "content-length",
                "location",
                "retry-after",
                "x-ratelimit-remaining",
                "x-ratelimit-reset",
                "content-encoding",
            }
        }
        if 300 <= response.status < 400:
            return Document(response.status, metadata.get("content-type", ""), b"", metadata)
        if metadata.get("content-encoding", "identity").lower() not in {"identity", ""}:
            raise AcquisitionError("UNSUPPORTED_ENCODING", "Compressed HTTP metadata responses are not supported.")
        chunks = []
        total = 0
        while True:
            if time.monotonic() > expires:
                raise AcquisitionError("NETWORK_TIMEOUT", "The metadata download exceeded its deadline.")
            chunk = response.read1(min(65536, max_bytes + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise AcquisitionError("DOWNLOAD_TOO_LARGE", "The source response exceeds the download limit.")
            chunks.append(chunk)
        return Document(response.status, metadata.get("content-type", ""), b"".join(chunks), metadata)
    except (OSError, ssl.SSLError, http.client.HTTPException):
        raise AcquisitionError("NETWORK_UNAVAILABLE", "The public source could not be retrieved securely.") from None
    finally:
        timer.cancel()
        connection.close()
