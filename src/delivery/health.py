"""
Deployment health verification (Phase 9) with SSRF protection.

A health URL is accepted only when:
- it is https (http is refused), has no credentials, fragments or unusual ports;
- its host is listed in the *target's* registered `allowed_hosts` (URLs from
  repository files or deployment outputs are never trusted on their own);
- every address the host resolves to is public (no loopback, private, link-local,
  multicast, reserved or cloud-metadata ranges), and the connection goes to one of
  those vetted addresses (no DNS rebinding between check and use);
- redirects are not followed; responses are size- and time-bounded.

No check available -> INCOMPLETE (never success).
"""

import ipaddress
import socket
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

MAX_BODY = 64 * 1024
Resolver = Callable[[str, int], list[str]]


class HealthError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def system_resolver(host: str, port: int) -> list[str]:
    return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)})


def validate_url(
    url: str, allowed_hosts: list[str], resolver: Resolver = system_resolver
) -> tuple[str, int, str, list[str]]:
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise HealthError("INSECURE_URL", "Health checks use https only.")
    if parts.username or parts.password or parts.fragment:
        raise HealthError("INVALID_URL", "Credentials and fragments are not allowed in health URLs.")
    host = (parts.hostname or "").lower().rstrip(".")
    port = parts.port or 443
    if port not in (443, 8443):
        raise HealthError("PORT_NOT_ALLOWED", "Only ports 443 and 8443 are allowed.")
    if not host or host not in {h.lower().rstrip(".") for h in allowed_hosts}:
        raise HealthError("HOST_NOT_ALLOWED", "The health host is not registered for this deployment target.")
    try:
        ipaddress.ip_address(host)
        raise HealthError("IP_LITERAL_NOT_ALLOWED", "Use a registered hostname, not an IP address.")
    except ValueError:
        pass
    try:
        addresses = resolver(host, port)
    except OSError:
        raise HealthError("DNS_FAILED", "The health host could not be resolved.") from None
    if not addresses:
        raise HealthError("DNS_FAILED", "The health host has no addresses.")
    for a in addresses:
        ip = ipaddress.ip_address(a)
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_private
            or str(ip) in ("169.254.169.254", "fd00:ec2::254")
        ):
            raise HealthError("ADDRESS_NOT_ALLOWED", "The health host resolves to a non-public address.")
    return host, port, (parts.path or "/") + (f"?{parts.query}" if parts.query else ""), addresses


@dataclass
class HttpResult:
    status: int
    body: bytes


Fetcher = Callable[[str, str, int, str, float], HttpResult]


def pinned_https_get(host: str, address: str, port: int, path: str, timeout: float) -> HttpResult:
    """GET over TLS to the vetted address, with SNI and certificate verification for the registered hostname."""
    context = ssl.create_default_context()
    with socket.create_connection((address, port), timeout=timeout) as raw:
        with context.wrap_socket(raw, server_hostname=host) as tls:
            request = (
                f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: BuildSphere-Health\r\n"
                "Accept: */*\r\nConnection: close\r\n\r\n"
            ).encode()
            tls.sendall(request)
            data = b""
            while len(data) <= MAX_BODY + 8192:
                chunk = tls.recv(8192)
                if not chunk:
                    break
                data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    try:
        status = int(head.split(b" ", 2)[1])
    except (IndexError, ValueError):
        raise HealthError("INVALID_RESPONSE", "The health endpoint returned an invalid response.") from None
    return HttpResult(status, body[:MAX_BODY])


def check(
    url: str,
    allowed_hosts: list[str],
    *,
    resolver: Resolver = system_resolver,
    fetch: Fetcher = pinned_https_get,
    timeout: float = 10.0,
    expect_status: int = 200,
) -> dict[str, Any]:
    try:
        host, port, path, addresses = validate_url(url, allowed_hosts, resolver)
        result = fetch(host, addresses[0], port, path, timeout)
    except HealthError as exc:
        return {
            "kind": "http",
            "available": exc.code in ("DNS_FAILED", "INVALID_RESPONSE"),
            "healthy": False,
            "code": exc.code,
            "detail": exc.message,
            "url_host": urlsplit(url).hostname,
        }
    except (OSError, ssl.SSLError) as exc:
        return {
            "kind": "http",
            "available": True,
            "healthy": False,
            "code": "UNREACHABLE",
            "detail": type(exc).__name__,
            "url_host": urlsplit(url).hostname,
        }
    if 300 <= result.status < 400:
        return {
            "kind": "http",
            "available": True,
            "healthy": False,
            "code": "REDIRECT_REFUSED",
            "status": result.status,
            "url_host": host,
        }
    return {
        "kind": "http",
        "available": True,
        "healthy": result.status == expect_status,
        "status": result.status,
        "url_host": host,
        "address": addresses[0],
    }
