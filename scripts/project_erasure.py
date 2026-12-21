"""Advance one erasure step during exclusive, private maintenance."""

import argparse
from uuid import UUID

import api  # noqa: F401 — Register complete platform schema metadata.
from src.platform.database import get_session_factory
from src.platform.erasure_worker import advance


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", type=UUID)
    parser.add_argument("--confirm-api-and-workers-stopped", action="store_true", required=True)
    args = parser.parse_args()
    with get_session_factory()() as session:
        print(advance(session, args.operation, maintenance_confirmed=args.confirm_api_and_workers_stopped))


if __name__ == "__main__":
    main()
