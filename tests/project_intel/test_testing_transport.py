"""Controlled TLS transport fixture; not evidence of a customer website test."""

import base64
import socket
import ssl
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from src.sandbox.testing_network import fetch_authorized, request_authorized


def test_real_tls_relay_pins_address_validates_redirects_and_omits_credentials(monkeypatch, tmp_path):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "owned.example")])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(minutes=1))
        .not_valid_after(datetime.now(UTC) + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("owned.example")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    received = []
    bodies = []
    names = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(dict(self.headers))
            bodies.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"accepted":true}')

        def do_GET(self):
            received.append(dict(self.headers))
            self.send_response(302 if self.path != "/" else 200)
            if self.path == "/outside":
                self.send_header("Location", "https://unauthorized.example/")
            elif self.path == "/redirect":
                self.send_header("Location", "/")
            self.send_header("Set-Cookie", "sensitive=not-forwarded")
            self.end_headers()
            self.wfile.write(b"Actual TLS response")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(str(cert_path), str(key_path))
    server_context.set_servername_callback(lambda connection, name, context: names.append(name))
    server.socket = server_context.wrap_socket(server.socket, server_side=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    original_connect = socket.create_connection
    client_context = ssl.create_default_context(cafile=str(cert_path))
    pinned = []

    def connect(address, timeout):
        pinned.append(address)
        return original_connect(server.server_address, timeout=timeout)

    original_dns = socket.getaddrinfo
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: (
            [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]
            if args[0] == "owned.example"
            else original_dns(*args, **kwargs)
        ),
    )
    monkeypatch.setattr(socket, "create_connection", connect)
    monkeypatch.setattr(ssl, "create_default_context", lambda: client_context)
    target = {"url": "https://owned.example/", "allowed_paths": ["/", "/outside", "/redirect"]}
    try:
        result = fetch_authorized(target["url"], target, "Controlled mobile browser")
        assert result and base64.b64decode(result["body"]) == b"Actual TLS response"
        assert "set-cookie" not in result["headers"]
        assert fetch_authorized("https://owned.example/outside", target) is None
        assert fetch_authorized("https://owned.example/redirect", target)["headers"]["location"] == "/"
        assert pinned == [("8.8.8.8", 443)] * 3
        assert names == ["owned.example"] * 3
        assert all("Cookie" not in headers and "Authorization" not in headers for headers in received)
        assert received[0]["User-Agent"] == "Controlled mobile browser"
        # Phase 12: a selected disposable profile is sent only on this request.
        submitted = request_authorized(
            "https://owned.example/submit",
            {"url": target["url"], "allowed_paths": ["/submit"]},
            method="POST",
            body=b'{"disposable":"value"}',
            authorization="Bearer disposable-controlled-test",
        )
        assert submitted and submitted["status"] == 201
        assert base64.b64decode(submitted["body"]) == b'{"accepted":true}'
        assert submitted["http_duration_ms"] > 0
        assert received[-1]["Authorization"] == "Bearer disposable-controlled-test"
        assert "Cookie" not in received[-1]
        assert bodies == [b'{"disposable":"value"}']
        assert pinned[-1] == ("8.8.8.8", 443) and names[-1] == "owned.example"
        assert fetch_authorized(target["url"], target)
        assert "Authorization" not in received[-1] and "Cookie" not in received[-1]
        before = len(received)
        assert request_authorized(target["url"], target, authorization="Bearer invalid\r\nInjected: bad") is None
        assert len(received) == before
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
