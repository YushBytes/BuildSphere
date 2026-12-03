"""
Boom worker process:  python -m src.workflows.worker [--worker-id ID] [--lease-seconds N]

Runs tasks for every registered workflow. Safe to run several replicas:
claims are atomic, leases are renewed by heartbeats and completions are
fenced. Stops cleanly on SIGINT/SIGTERM after the current task.
"""

import argparse
import logging
import os
import signal
import socket
import threading

from src.boom.engine.worker import TaskWorker
from src.platform.database import get_session_factory

from .definitions import build_registry


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="BuildSphere Boom worker")
    parser.add_argument("--worker-id", default=f"{socket.gethostname()}-{os.getpid()}")
    parser.add_argument("--lease-seconds", type=int, default=60)
    parser.add_argument("--poll-interval", type=float, default=1.0)
    args = parser.parse_args(argv)
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    worker = TaskWorker(
        build_registry(), get_session_factory(), worker_id=args.worker_id, lease_seconds=args.lease_seconds
    )
    logging.getLogger("buildsphere.worker").info("Worker %s started", args.worker_id)
    worker.run_forever(poll_interval=args.poll_interval, stop=stop)


if __name__ == "__main__":
    main()
