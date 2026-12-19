"""Credential-free HTTPS relay with exact grants, DNS pinning and bounded reads."""

import base64
import http.client
import ipaddress
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import BoundedSemaphore, Timer
from urllib.parse import urljoin, urlsplit

_DNS_WORKERS = ThreadPoolExecutor(max_workers=4)
_DNS_SLOTS = BoundedSemaphore(4)


def _resolve(hostname: str) -> set[str]:
    try:
        return {str(item[4][0]) for item in socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)}
    finally:
        _DNS_SLOTS.release()


def public_address(value: str) -> bool:
    address = ipaddress.ip_address(value)
    if not address.is_global or address.is_multicast or address.is_reserved:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped or address.sixtofour or address.teredo:
            return False
        if address in ipaddress.ip_network("64:ff9b::/96") or address in ipaddress.ip_network("64:ff9b:1::/48"):
            return False
    return True


def authorized_resource(url: str, target: dict) -> tuple[str, str]:
    parsed = urlsplit(url)
    approved = urlsplit(target["url"])
    hostname = parsed.hostname.encode("idna").decode("ascii") if parsed.hostname else ""
    approved_host = approved.hostname.encode("idna").decode("ascii") if approved.hostname else ""
    resource = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
    if (
        parsed.scheme != "https"
        or hostname != approved_host
        or parsed.port not in {None, 443}
        or parsed.username
        or parsed.password
        or resource not in target["allowed_paths"]
    ):
        raise ValueError("The website request is outside its exact authorization grant")
    if not hostname:
        raise ValueError("An explicit website hostname is required")
    return hostname, resource


def fetch_authorized(url: str, target: dict, user_agent: str = "BuildSphere-Authorized-Testing/1") -> dict | None:
    return request_authorized(url, target, user_agent=user_agent)


def request_authorized(
    url: str,
    target: dict,
    *,
    method: str = "GET",
    body: bytes = b"",
    authorization: str = "",
    user_agent: str = "BuildSphere-Authorized-Testing/1",
) -> dict | None:
    try:
        if (
            method not in {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
            or len(body) > 8192
            or len(authorization) > 2048
            or any(char in authorization for char in "\r\n")
        ):
            return None
        hostname, resource = authorized_resource(url, target)
        if not _DNS_SLOTS.acquire(blocking=False):
            return None
        addresses = _DNS_WORKERS.submit(_resolve, hostname).result(timeout=2)
        if not addresses or len(addresses) > 16 or any(not public_address(address) for address in addresses):
            return None
        address = sorted(addresses)[0]
        tls_context = ssl.create_default_context()
        active_socket: list[socket.socket] = []

        class PinnedConnection(http.client.HTTPSConnection):
            def connect(self):
                connection = socket.create_connection((address, 443), timeout=3)
                self.sock = tls_context.wrap_socket(connection, server_hostname=hostname)
                active_socket.append(self.sock)

        connection = PinnedConnection(hostname, timeout=3, context=tls_context)

        def stop_connection():
            try:
                if active_socket:
                    active_socket[0].shutdown(socket.SHUT_RDWR)
                connection.close()
            except OSError:
                pass

        deadline = Timer(5, stop_connection)
        deadline.daemon = True
        deadline.start()
        try:
            if len(user_agent) > 300 or "\r" in user_agent or "\n" in user_agent:
                return None
            outgoing = {"User-Agent": user_agent, "Accept": "*/*", "Content-Type": "application/json"}
            if authorization:
                outgoing["Authorization"] = authorization
            started = time.perf_counter()
            connection.request(method, resource, body=body or None, headers=outgoing)
            response = connection.getresponse()
            body = response.read(524289)
            if len(body) > 524288:
                return None
            headers = {}
            for name in (
                "Content-Type",
                "Content-Encoding",
                "Content-Security-Policy",
                "X-Content-Type-Options",
                "Location",
            ):
                value = response.getheader(name)
                if value:
                    if len(value) > 2048:
                        return None
                    headers[name.lower()] = value
            if "location" in headers:
                authorized_resource(urljoin(url, headers["location"]), target)
            return {
                "status": response.status,
                "headers": headers,
                "body": base64.b64encode(body).decode(),
                "http_duration_ms": round((time.perf_counter() - started) * 1000, 3),
            }
        finally:
            deadline.cancel()
            connection.close()
            if active_socket:
                active_socket[0].close()
    except (ValueError, OSError, TimeoutError, http.client.HTTPException):
        return None
