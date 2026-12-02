"""Private Odoo delivery process and operator commands."""

import argparse
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import signal
import sqlite3
import threading
import time

from app.services.commercial_features import load_commercial_features
from app.services.delivery_outbox import DeliveryOutbox, RETRY_CODES, backoff
from app.services.estimate_store import EstimateStore
from app.services.odoo_delivery import OdooRPC, RpcFailure, read_destination


logger = logging.getLogger(__name__)
HEARTBEAT = Path("/tmp/quote-delivery-heartbeat")


@dataclass(frozen=True)
class WorkerLimits:
    rpc_seconds: int = 8
    lease_seconds: int = 60
    poll_seconds: int = 2
    max_attempts: int = 8
    retry_base_seconds: int = 10
    retry_cap_seconds: int = 1800

    @classmethod
    def from_env(cls):
        values = {}
        for name, low, high in (
            ("rpc_seconds", 1, 30), ("lease_seconds", 10, 300), ("poll_seconds", 1, 10),
            ("max_attempts", 1, 20), ("retry_base_seconds", 1, 60), ("retry_cap_seconds", 1, 86400),
        ):
            key = f"COMMERCIAL_DELIVERY_{name.upper()}"
            raw = os.getenv(key, str(getattr(cls, name)))
            if not raw.isascii() or not raw.isdecimal() or len(raw) > 5 or not low <= int(raw) <= high:
                raise ValueError("Invalid delivery limits.")
            values[name] = int(raw)
        limits = cls(**values)
        if limits.lease_seconds <= 2 * limits.rpc_seconds + 5 or limits.retry_cap_seconds < limits.retry_base_seconds:
            raise ValueError("Invalid delivery limits.")
        return limits


class DeliveryWorker:
    def __init__(self, outbox, rpc, limits, clock=time.time):
        self.outbox, self.rpc, self.limits, self.clock = outbox, rpc, limits, clock

    def step(self):
        claim = self.outbox.claim(self.clock(), self.limits.lease_seconds, self.limits.max_attempts)
        if not claim:
            return False
        delay, code, receipt = 0, None, None
        try:
            # Any previous lease may have submitted and lost its reply, even
            # when its owner never recorded a failure.
            result = self.rpc.lookup(claim.request_id) if claim.attempts > 1 else {"status": "not_found"}
            if result["status"] == "not_found" and claim.cycle_attempt <= self.limits.max_attempts:
                result = self.rpc.send(json.loads(claim.payload))
            match result["status"]:
                case "processed" | "already_processed":
                    status, receipt = "delivered", result
                case "not_found":
                    status, code = "manual_review", "retry_exhausted"
                case "conflict" | "needs_review":
                    status, code = "manual_review", result["code"]
                case _:
                    raise RpcFailure("invalid_response")
        except RpcFailure as error:
            code = error.code
            if code == "shutdown":
                # Leave the lease for bounded recovery. A stopped request can
                # still have committed on the destination.
                return True
            if code in {"validation", "authorization"}:
                status = "permanent_failure"
            elif code in RETRY_CODES and claim.cycle_attempt <= self.limits.max_attempts:
                status = "retry"
                delay = backoff(claim.cycle_attempt, self.limits.retry_base_seconds, self.limits.retry_cap_seconds)
            else:
                status = "manual_review"
        self.outbox.finish(claim, self.clock(), status, delay=delay, code=code, receipt=receipt)
        return True


def main():
    parser = argparse.ArgumentParser(description="Private Odoo delivery worker.")
    commands = parser.add_subparsers(dest="command")
    for command in ("run", "health", "status", "review"):
        commands.add_parser(command)
    commands.add_parser("replay").add_argument("event_id")
    args = parser.parse_args()
    command = args.command or "run"
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        features = load_commercial_features()
        if command in {"run", "health", "replay"} and not features.odoo:
            logger.info("Odoo delivery is disabled.")
            return 0 if command == "run" else 1
        limits = WorkerLimits.from_env()
        if command == "health":
            age = time.time() - HEARTBEAT.stat().st_mtime
            return 0 if 0 <= age < limits.lease_seconds + limits.poll_seconds + 5 else 1
        if not features.storage_dir:
            raise ValueError("Delivery storage is not configured.")
        destination = None
        if command in {"run", "replay"}:
            destination = read_destination(os.getenv("COMMERCIAL_ODOO_CONFIG_FILE"), os.getenv("APP_ENV", "production"))
        outbox = DeliveryOutbox(EstimateStore(features), destination)
        if command == "status":
            print(json.dumps(outbox.status(time.time()), sort_keys=True))
            return 0
        if command == "review":
            print(json.dumps(outbox.review(), sort_keys=True))
            return 0
        if command == "replay":
            if outbox.replay(args.event_id, time.time()):
                logger.info("Odoo delivery scheduled for reconciliation.")
                return 0
            logger.warning("Odoo replay was rejected.")
            return 1

        stop = threading.Event()
        for signum in (signal.SIGTERM, signal.SIGINT):
            signal.signal(signum, lambda *_: stop.set())
        worker = DeliveryWorker(outbox, OdooRPC(destination, limits.rpc_seconds, stop), limits)
        logger.info("Odoo delivery worker started.")
        while not stop.is_set():
            try:
                worked = worker.step()
                HEARTBEAT.touch()
                if worked:
                    continue
            except (OSError, sqlite3.Error, ValueError):
                logger.warning("Odoo delivery storage or runtime is unavailable.")
                # Preserve the last successful heartbeat so prolonged storage
                # problems are visible in the private health check.
                stop.wait(max(5, limits.poll_seconds))
                continue
            stop.wait(limits.poll_seconds)
        HEARTBEAT.unlink(missing_ok=True)
        logger.info("Odoo delivery worker stopped.")
        return 0
    except (OSError, sqlite3.Error, ValueError):
        logger.error("Odoo delivery configuration or storage is unavailable.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
