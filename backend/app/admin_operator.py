"""Provision the administrator or revoke all sessions from a private terminal."""

import argparse
import getpass
import sqlite3
import sys
import warnings

from app.services.admin_auth import AdminStore, storage_directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("provision", "revoke-sessions"))
    arguments = parser.parse_args()
    try:
        store = AdminStore(storage_directory())
        if arguments.operation == "provision":
            if not sys.stdin.isatty() or not sys.stderr.isatty():
                parser.exit(1, "Provisioning requires a private interactive terminal.\n")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("Administrator password: ")
                if password != getpass.getpass("Confirm administrator password: "):
                    parser.exit(1, "Passwords do not match.\n")
            store.provision(password)
            print("Administrator provisioned. Prior sessions were revoked.")
        else:
            store.revoke()
            print("Administrator sessions revoked.")
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        parser.exit(1, "Provisioning cancelled.\n")
    except (OSError, RuntimeError, sqlite3.Error, ValueError):
        parser.exit(1, "Administration operation failed. Check private storage permissions and password requirements.\n")


if __name__ == "__main__":
    main()
