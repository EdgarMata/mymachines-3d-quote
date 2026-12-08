"""Private Odoo delivery process and operator commands."""

import argparse
from dataclasses import dataclass
import json
import logging
import os
import re
from pathlib import Path
import signal
import sqlite3
import threading
import time

from app.services.commercial_features import load_commercial_features
from app.services.delivery_outbox import DeliveryOutbox, RETRY_CODES, backoff
from app.services.estimate_store import EstimateStore
from app.services.email_delivery import EMAIL_TARGETS, EmailDestination, EmailOutbox, EmailRPC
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
    for name in ("email-status", "email-review", "email-held", "email-admit", "email-suppress", "email-replay"):
        subcommand = commands.add_parser(name)
        if name in {"email-admit", "email-suppress", "email-replay"}:
            subcommand.add_argument("event_id")
        if name == "email-replay":
            subcommand.add_argument("target", choices=EMAIL_TARGETS)
    args = parser.parse_args()
    command = args.command or "run"
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        features = load_commercial_features()
        if command in {"run", "health"} and not (features.odoo or features.email):
            logger.info("Odoo delivery is disabled.")
            return 0 if command == "run" else 1
        if command == "replay" and not features.odoo:
            return 1
        email_mutation = command in {"email-admit", "email-replay"}
        if email_mutation and not features.email:
            return 1
        limits = WorkerLimits.from_env()
        if command == "health":
            age = time.time() - HEARTBEAT.stat().st_mtime
            return 0 if 0 <= age < limits.lease_seconds + len(EMAIL_TARGETS) * limits.rpc_seconds + limits.poll_seconds + 5 else 1
        if not features.storage_dir:
            raise ValueError("Delivery storage is not configured.")
        destination = None
        if command in {"run", "replay"} or email_mutation:
            destination = read_destination(os.getenv("COMMERCIAL_ODOO_CONFIG_FILE"), os.getenv("APP_ENV", "production"))
        email_destination = None
        if email_mutation or command == "run" and features.email:
            policy = os.getenv("COMMERCIAL_EMAIL_POLICY_REFERENCE", "")
            if re.fullmatch(r"[a-f0-9]{64}", policy):
                email_destination = EmailDestination(destination, policy)
            elif features.odoo and command == "run":
                logger.warning("Email delivery policy is unavailable. CRM delivery remains active.")
            else:
                raise ValueError("Email delivery policy is unavailable.")
        store = EstimateStore(features)
        outbox = DeliveryOutbox(store, destination)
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
        if command.startswith("email-"):
            email = EmailOutbox(store, email_destination, getattr(args, "target", "email"))
            if command == "email-held":
                print(json.dumps(email.held(), sort_keys=True))
            elif command in {"email-status", "email-review"}:
                result = {}
                for target in EMAIL_TARGETS:
                    channel = EmailOutbox(store, None, target)
                    if command == "email-status":
                        counts = channel.status(time.time())
                        counts["accepted_by_odoo"] = counts.pop("delivered")
                        result[target] = counts
                    else:
                        result[target] = channel.review()
                print(json.dumps(result, sort_keys=True))
            else:
                operation = {"email-admit": email.admit, "email-suppress": email.suppress, "email-replay": email.replay}
                return 0 if operation[command](args.event_id, time.time()) else 1
            return 0

        stop = threading.Event()
        for signum in (signal.SIGTERM, signal.SIGINT):
            signal.signal(signum, lambda *_: stop.set())
        workers = []
        if features.odoo:
            workers.append(DeliveryWorker(
                outbox,
                OdooRPC(destination, limits.rpc_seconds, stop, store=store, lease_seconds=limits.lease_seconds),
                limits,
            ))
        if email_destination:
            for target in EMAIL_TARGETS:
                workers.append(DeliveryWorker(EmailOutbox(store, email_destination, target),
                                               EmailRPC(email_destination, target, limits.rpc_seconds, stop), limits))
        logger.info("Odoo delivery worker started.")
        while not stop.is_set():
            worked = False
            available = False
            for worker in workers:
                if stop.is_set():
                    break
                try:
                    worked = worker.step() or worked
                    available = True
                except (OSError, sqlite3.Error, ValueError):
                    logger.warning("Commercial delivery storage or runtime is unavailable.")
            if available:
                HEARTBEAT.touch()
            if not worked:
                stop.wait(limits.poll_seconds if available else max(5, limits.poll_seconds))
        HEARTBEAT.unlink(missing_ok=True)
        logger.info("Odoo delivery worker stopped.")
        return 0
    except (OSError, sqlite3.Error, ValueError):
        logger.error("Odoo delivery configuration or storage is unavailable.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
