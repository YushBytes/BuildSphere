"""
Production configuration preflight (Phase 12). Run with the deployment's environment BEFORE starting services:

    ENVIRONMENT=production ... python scripts/check_production_config.py

Exits 0 when the configuration would start, 1 with every problem listed otherwise. Prints setting NAMES only, never
values (the environment may contain secrets).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    from src import config

    config.get_settings.cache_clear()
    try:
        settings = config.get_settings()
    except ValueError as exc:
        message = str(exc)
        problems = (
            message.split(": ", 1)[1].split("; ") if "insecure production configuration" in message else [message]
        )
        print(json.dumps({"ok": False, "problems": problems}, indent=2))
        return 1
    if not settings.is_production:
        print(json.dumps({"ok": False, "problems": ["ENVIRONMENT is not production; nothing was validated"]}, indent=2))
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "auth_mode": settings.auth_mode,
                "secret_provider": settings.secret_provider,
                "rate_limit_backend": settings.rate_limit_backend,
                "sandbox_backend": settings.sandbox_backend,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
