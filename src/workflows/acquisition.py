"""Acquisition composition: authorized repository credentials and bounded public observations."""

import hashlib
import io
import json
import zipfile
from typing import Any

from sqlalchemy.orm import Session

from src.acquisition.network import AcquisitionError, get, normalize_url
from src.config import get_settings
from src.platform.models import Project, User
from src.platform.secrets import service as secrets
from src.platform.secrets.models import PlatformSecret
from src.platform.services import authorization
from src.project_intel.api_documents import parse_document
from src.project_intel.github import GitHubClient


def check_credential(db: Session, project: Project, user: User, reference: str) -> None:
    authorization.require_project_admin(db, project_id=project.id, user=user)
    match = secrets.REFERENCE.fullmatch(reference)
    record = db.get(PlatformSecret, match.group(1)) if match else None
    if record is None or record.organization_id != project.organization_id or record.project_id != project.id:
        raise secrets.SecretError("SECRET_NOT_FOUND", "Project-scoped repository credential not found.", 404)
    if record.purpose != "repository" or record.environment_id is not None or record.state != "active":
        raise secrets.SecretError(
            "SECRET_NOT_USABLE", "Use an active project-scoped repository credential without an environment scope.", 403
        )


def github_client(db: Session, project: Project, user: User, reference: str | None = None) -> GitHubClient:
    token = None
    if reference:
        check_credential(db, project, user, reference)
        token = secrets.resolve(
            db,
            reference,
            organization_id=project.organization_id,
            project_id=project.id,
            environment_id=None,
            purpose="repository",
            actor=f"source-acquisition:{user.id}",
        )
    settings = get_settings()
    return GitHubClient(
        token=token,
        allow_private=bool(reference),
        max_requests=settings.pi_github_max_requests,
        timeout=settings.pi_github_timeout_seconds,
    )


def package_document(name: str, data: bytes) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, data)
    return stream.getvalue()


def public_document(url: str) -> tuple[bytes, dict[str, Any]]:
    url = normalize_url(url)
    response = get(url, max_bytes=min(512 * 1024, get_settings().pi_max_file_bytes))
    if 300 <= response.status < 400:
        raise AcquisitionError(
            "REDIRECT_REFUSED", "Use the final canonical HTTPS metadata URL; redirects are not followed."
        )
    if response.status != 200:
        raise AcquisitionError("SOURCE_HTTP_ERROR", "The public source did not return HTTP 200.")
    try:
        text = response.body.decode("utf-8")
    except UnicodeDecodeError:
        raise AcquisitionError("UNSUPPORTED_ENCODING", "Public metadata must be UTF-8.") from None
    content_type = response.content_type.split(";")[0].strip().lower()
    if content_type in {"application/json", "application/yaml", "text/yaml", "application/x-yaml", "text/plain"}:
        try:
            parse_document(text)
            name, scope = ("openapi.json" if text.lstrip().startswith("{") else "openapi.yaml"), "api"
        except ValueError:
            if content_type != "application/json":
                raise AcquisitionError(
                    "UNSUPPORTED_DOCUMENT", "The response is not a supported OpenAPI document or HTML page."
                ) from None
            try:
                json.loads(text)
            except (ValueError, RecursionError):
                raise AcquisitionError("INVALID_JSON", "The public response is not valid bounded JSON.") from None
            name, scope = "observation.json", "api"
    elif content_type == "text/html":
        name, scope = "public.html", "website"
    else:
        raise AcquisitionError(
            "UNSUPPORTED_DOCUMENT", "Only bounded public HTML, JSON or API specifications are supported."
        )
    return package_document(name, response.body), {
        "source_type": scope,
        "repository_url": url,
        "observed_sha256": hashlib.sha256(response.body).hexdigest(),
        "http_status": response.status,
        "content_type": content_type,
        "source_scope": "public metadata only; server implementation unavailable",
    }
