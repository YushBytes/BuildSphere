"""
Provider-neutral OpenID Connect relying party (Phase 12, ADR-019).

Authorization code flow with PKCE (S256), state and nonce. ID tokens are verified with PyJWT against the
issuer's published keys (JWKS): signature with an allow-listed asymmetric algorithm, issuer (exact match),
audience (must contain the client id; `azp` must equal it when several audiences are present), expiry,
issued-at and not-before with a bounded clock skew, and the nonce of this login. Anything that cannot be
verified raises `OIDCError`; callers turn that into a generic 401 and never echo provider responses.

HTTP: HTTPS only (an explicit test transport may be injected), no redirects followed, bounded response
sizes and timeouts. Discovery and JWKS documents are cached; an unknown key id triggers at most one JWKS
refresh per minute (key rotation without allowing key-id flooding).
"""

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import jwt

MAX_DOCUMENT_BYTES = 512 * 1024
ALLOWED_ALGORITHMS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384")

# (method, url, headers, body, timeout) -> (status, body)
Transport = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, bytes]]


class OIDCError(Exception):
    """A login could not be verified. `code` is safe to log; the message never contains tokens."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201
        return None


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
) -> tuple[int, bytes]:
    if not url.startswith("https://"):
        raise OIDCError("insecure_endpoint", "OIDC endpoints must use HTTPS.")
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.read(MAX_DOCUMENT_BYTES + 1)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(MAX_DOCUMENT_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise OIDCError("provider_unreachable", "The identity provider could not be reached.") from None


@dataclass(frozen=True)
class OIDCConfig:
    issuer: str
    client_id: str
    redirect_uri: str
    client_secret: str = ""  # empty: public client (PKCE only)
    scopes: str = "openid email profile"
    clock_skew_seconds: int = 60
    timeout_seconds: float = 10.0
    algorithms: tuple[str, ...] = ("RS256", "ES256", "PS256")


@dataclass(frozen=True)
class LoginRequest:
    authorization_url: str
    state: str
    nonce: str
    code_verifier: str


@dataclass(frozen=True)
class VerifiedIdentity:
    issuer: str
    subject: str
    email: str | None
    email_verified: bool
    name: str | None
    claims: dict[str, Any]


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def pkce_challenge(verifier: str) -> str:
    return _b64url(hashlib.sha256(verifier.encode("ascii")).digest())


class OIDCClient:
    def __init__(
        self, config: OIDCConfig, *, transport: Transport = urllib_transport, clock: Callable[[], float] = time.time
    ):
        bad = [a for a in config.algorithms if a not in ALLOWED_ALGORITHMS]
        if bad or not config.algorithms:
            raise OIDCError("invalid_configuration", f"Unsupported ID token algorithms: {bad or 'none'}.")
        self.config, self.transport, self.clock = config, transport, clock
        self._lock = threading.Lock()
        self._discovery: tuple[float, dict[str, Any]] | None = None
        self._jwks: tuple[float, dict[str, Any]] | None = None
        self._last_jwks_refresh = 0.0

    # ── HTTP ───────────────────────────────────────────────────────────────

    def _json(self, method: str, url: str, *, headers: dict[str, str] | None = None, body: bytes | None = None) -> Any:
        status, raw = self.transport(
            method, url, headers or {"Accept": "application/json"}, body, self.config.timeout_seconds
        )
        if len(raw) > MAX_DOCUMENT_BYTES:
            raise OIDCError("response_too_large")
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise OIDCError("invalid_response", "The identity provider returned an invalid response.") from None
        if status >= 400:
            # Never propagate provider error bodies (they can contain request details).
            error = doc.get("error") if isinstance(doc, dict) else None
            code = error if isinstance(error, str) else "provider_error"
            raise OIDCError("provider_rejected", f"The identity provider refused the request ({code[:40]}).")
        return doc

    def discovery(self) -> dict[str, Any]:
        with self._lock:
            if self._discovery and self.clock() - self._discovery[0] < 3600:
                return self._discovery[1]
        url = self.config.issuer.rstrip("/") + "/.well-known/openid-configuration"
        doc = self._json("GET", url)
        if not isinstance(doc, dict) or doc.get("issuer") != self.config.issuer:
            # The discovery document must describe exactly the configured issuer (mix-up protection).
            raise OIDCError("issuer_mismatch", "The discovery document does not match the configured issuer.")
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not isinstance(doc.get(key), str) or not doc[key]:
                raise OIDCError("invalid_discovery", f"The discovery document has no {key}.")
        with self._lock:
            self._discovery = (self.clock(), doc)
        return doc

    def _keys(self, *, refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            cached = self._jwks
            if cached and not refresh and self.clock() - cached[0] < 3600:
                return cached[1]
            if refresh and self.clock() - self._last_jwks_refresh < 60 and cached:
                return cached[1]
            self._last_jwks_refresh = self.clock()
        doc = self._json("GET", self.discovery()["jwks_uri"])
        if not isinstance(doc, dict) or not isinstance(doc.get("keys"), list):
            raise OIDCError("invalid_jwks", "The identity provider's key set is invalid.")
        with self._lock:
            self._jwks = (self.clock(), doc)
        return doc

    def _key_for(self, kid: str | None, alg: str) -> Any:
        for attempt in (False, True):
            for entry in self._keys(refresh=attempt).get("keys", []):
                if not isinstance(entry, dict) or entry.get("use", "sig") != "sig":
                    continue
                if kid is not None and entry.get("kid") != kid:
                    continue
                if entry.get("alg") and entry["alg"] != alg:
                    continue
                try:
                    return jwt.PyJWK(entry, algorithm=alg).key
                except jwt.PyJWKError:
                    continue
        raise OIDCError("unknown_signing_key", "The ID token was signed with an unknown key.")

    # ── flow ───────────────────────────────────────────────────────────────

    def begin(self) -> LoginRequest:
        d = self.discovery()
        state, nonce, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(64)[:96]
        params = {
            "response_type": "code",
            "client_id": self.config.client_id,
            "redirect_uri": self.config.redirect_uri,
            "scope": self.config.scopes,
            "state": state,
            "nonce": nonce,
            "code_challenge": pkce_challenge(verifier),
            "code_challenge_method": "S256",
        }
        sep = "&" if "?" in d["authorization_endpoint"] else "?"
        return LoginRequest(d["authorization_endpoint"] + sep + urllib.parse.urlencode(params), state, nonce, verifier)

    def exchange(self, code: str, *, code_verifier: str) -> str:
        """Exchanges the authorization code (with the PKCE verifier) and returns the raw ID token."""
        if not code or len(code) > 2048:
            raise OIDCError("invalid_code")
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.config.redirect_uri,
            "client_id": self.config.client_id,
            "code_verifier": code_verifier,
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
        if self.config.client_secret:
            client_id = urllib.parse.quote(self.config.client_id, safe="")
            basic = f"{client_id}:{urllib.parse.quote(self.config.client_secret, safe='')}"
            headers["Authorization"] = "Basic " + base64.b64encode(basic.encode()).decode()
        doc = self._json(
            "POST", self.discovery()["token_endpoint"], headers=headers, body=urllib.parse.urlencode(form).encode()
        )
        token = doc.get("id_token") if isinstance(doc, dict) else None
        if not isinstance(token, str) or not token:
            raise OIDCError("no_id_token", "The identity provider returned no ID token.")
        return token

    def verify(self, id_token: str, *, nonce: str) -> VerifiedIdentity:
        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.PyJWTError:
            raise OIDCError("malformed_token") from None
        alg = header.get("alg")
        if alg not in self.config.algorithms:
            # Rejects "none", HMAC (key confusion) and anything not explicitly allowed.
            raise OIDCError("algorithm_not_allowed")
        key = self._key_for(header.get("kid"), alg)
        try:
            claims = jwt.decode(
                id_token,
                key=key,
                algorithms=[alg],
                audience=self.config.client_id,
                issuer=self.config.issuer,
                leeway=self.config.clock_skew_seconds,
                options={"require": ["iss", "sub", "aud", "exp", "iat"], "verify_signature": True},
            )
        except jwt.ExpiredSignatureError:
            raise OIDCError("token_expired") from None
        except jwt.InvalidAudienceError:
            raise OIDCError("audience_mismatch") from None
        except jwt.InvalidIssuerError:
            raise OIDCError("issuer_mismatch") from None
        except jwt.ImmatureSignatureError:
            raise OIDCError("token_not_yet_valid") from None
        except jwt.PyJWTError:
            raise OIDCError("invalid_token") from None
        now = self.clock()
        if float(claims["iat"]) > now + self.config.clock_skew_seconds:
            raise OIDCError("token_issued_in_future")
        aud = claims["aud"]
        if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != self.config.client_id:
            raise OIDCError("authorized_party_mismatch")
        if "azp" in claims and claims["azp"] != self.config.client_id:
            raise OIDCError("authorized_party_mismatch")
        if not nonce or not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
            raise OIDCError("nonce_mismatch")
        sub = claims["sub"]
        if not isinstance(sub, str) or not sub or len(sub) > 255:
            raise OIDCError("invalid_subject")
        email = claims.get("email") if isinstance(claims.get("email"), str) else None
        return VerifiedIdentity(
            issuer=claims["iss"],
            subject=sub,
            email=email,
            email_verified=claims.get("email_verified") is True,
            name=claims.get("name") if isinstance(claims.get("name"), str) else None,
            claims=claims,
        )

    def end_session_url(self) -> str | None:
        try:
            url = self.discovery().get("end_session_endpoint")
        except OIDCError:
            return None
        return url if isinstance(url, str) and url.startswith("https://") else None
