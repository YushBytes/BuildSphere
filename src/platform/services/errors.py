"""Service-layer exceptions, translated to HTTP responses in src/platform/api/."""


class NotFoundError(Exception):
    """The requested resource does not exist."""


class ForbiddenError(Exception):
    """The caller is authenticated but not authorized for this resource."""


class ConflictError(Exception):
    """The requested state change conflicts with existing data (e.g. duplicate slug)."""
