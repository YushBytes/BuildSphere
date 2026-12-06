"""
Operator commands (Phase 12). They act on the configured database (DATABASE_URL) and print JSON.

    python scripts/ops.py link-identity --user-id <uuid> --issuer https://login.example.com --subject <sub>
    python scripts/ops.py revoke-sessions --user-id <uuid> --reason "laptop lost"
    python scripts/ops.py reconcile-usage
    python scripts/ops.py purge-auth
    python scripts/ops.py readiness

`link-identity` is the only way to attach an external identity to an EXISTING user (identities are never linked by
e-mail address automatically).
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    link = sub.add_parser("link-identity")
    link.add_argument("--user-id", required=True)
    link.add_argument("--issuer", required=True)
    link.add_argument("--subject", required=True)
    revoke = sub.add_parser("revoke-sessions")
    revoke.add_argument("--user-id", required=True)
    revoke.add_argument("--reason", required=True)
    sub.add_parser("reconcile-usage")
    sub.add_parser("purge-auth")
    sub.add_parser("readiness")
    args = parser.parse_args()

    from src.config import get_settings
    from src.platform.auth import service as auth
    from src.platform.database import get_session_factory

    db = get_session_factory()()
    try:
        if args.command == "link-identity":
            row = auth.link_identity(db, user_id=args.user_id, issuer=args.issuer, subject=args.subject)
            out = {"ok": True, "identity_id": row.id}
        elif args.command == "revoke-sessions":
            out = {
                "ok": True,
                "revoked": auth.revoke_all(db, user_id=args.user_id, reason=args.reason[:40], actor_user_id=None),
            }
        elif args.command == "reconcile-usage":
            from src.platform.usage.service import reconcile_stale_reservations

            n = reconcile_stale_reservations(db, older_than_seconds=get_settings().usage_reservation_stale_seconds)
            out = {"ok": True, "settled": n}
        elif args.command == "purge-auth":
            out = {"ok": True, "purged": auth.purge_expired(db)}
        else:
            from src.platform.readiness import evaluate

            out = evaluate(db)
    except auth.AuthError as exc:
        out = {"ok": False, "error": exc.code}
    finally:
        db.close()
    print(json.dumps(out, indent=2, default=str))
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
