"""Single-operator credentials, rate limiting and expiring server-side sessions."""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
from threading import BoundedSemaphore
import time
from urllib.parse import urlsplit

from app.api_config import boolean_setting
from app.services.commercial_features import private_path
from app.services.private_sqlite import private_sqlite

DATABASE = "admin.sqlite3"
SCHEMA_VERSION = 1
DATABASE_LIMIT_BYTES = 256 * 1024
SESSION_SECONDS = 8 * 60 * 60
SESSION_LIMIT = 16
LOGIN_WINDOW = 60
LOGIN_LIMIT = 8
PASSWORD_MAX_BYTES = 256
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
HASH_SLOTS = BoundedSemaphore(2)


@dataclass(frozen=True)
class AdminSettings:
    directory: Path
    origin: str
    secure: bool

    @property
    def cookie(self):
        return "__Host-quote_admin_session" if self.secure else "quote_admin_session"


def storage_directory():
    directory = private_path("ADMIN_STORAGE_DIR")
    if directory is None:
        raise ValueError("Administration storage is not configured.")
    for name in ("COMMERCIAL_STORAGE_DIR", "COMMERCIAL_ANALYTICS_STORAGE_DIR"):
        if os.getenv(name):
            other = Path(os.environ[name]).resolve()
            if directory.resolve().is_relative_to(other) or other.is_relative_to(directory.resolve()):
                raise ValueError("Administration requires separate private storage.")
    return directory


def load_admin_settings(environment):
    try:
        if not boolean_setting("ADMIN_ENABLED", False):
            return None
        origin = os.environ.get("ADMIN_ORIGIN", "")
        address = urlsplit(origin)
        port = address.port
        secure = address.scheme == "https"
        if (not address.hostname or address.username is not None
                or any(char.isspace() or char in "%\\*" for char in origin)
                or origin != f"{address.scheme}://{address.netloc}"
                or origin != origin.lower()
                or port == (443 if secure else 80)
                or (not secure and (environment == "production" or address.scheme != "http"
                                    or address.hostname not in {"localhost", "127.0.0.1", "::1"}))):
            return None
        return AdminSettings(storage_directory(), origin, secure)
    except (OSError, RuntimeError, ValueError):
        return None


def password_bytes(password):
    if not isinstance(password, str):
        return b""
    try:
        encoded = password.encode("utf-8")
    except UnicodeError:
        return b""
    return encoded if len(encoded) <= PASSWORD_MAX_BYTES else b""


def password_hash(password, salt):
    # OWASP scrypt work factor of N=2^15, r=8, p=3.
    return hashlib.scrypt(password, salt=salt, n=2**15, r=8, p=3, dklen=32, maxmem=64 * 1024**2)


def session_key(token):
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        return None
    return hashlib.sha256(token.encode("ascii")).digest()


def csrf_token(token):
    return hmac.digest(token.encode("ascii"), b"quote-admin-csrf-v1", "sha256").hex()


class AdminStore:
    def __init__(self, directory, clock=time.time):
        self.directory = directory
        self.clock = clock

    @contextmanager
    def connect(self, *, readonly=False, initialize=False):
        with private_sqlite(self.directory, DATABASE, readonly=readonly) as db:
            if not readonly:
                db.execute("BEGIN IMMEDIATE")
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
            page_limit = DATABASE_LIMIT_BYTES // page_size
            if db.execute("PRAGMA page_count").fetchone()[0] > page_limit:
                raise ValueError("Administration storage exceeds its capacity.")
            if not readonly:
                db.execute(f"PRAGMA max_page_count = {page_limit}")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0 and initialize:
                db.execute("CREATE TABLE operator (id INTEGER PRIMARY KEY CHECK(id = 1), "
                           "salt BLOB NOT NULL, password_hash BLOB NOT NULL, epoch BLOB NOT NULL)")
                db.execute("CREATE TABLE session (id BLOB PRIMARY KEY, expires INTEGER NOT NULL)")
                db.execute("CREATE TABLE login_window (id INTEGER PRIMARY KEY CHECK(id = 1), "
                           "ends INTEGER NOT NULL, attempts INTEGER NOT NULL)")
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            elif version != SCHEMA_VERSION:
                raise ValueError("Unsupported administration storage version.")
            yield db
            if not readonly:
                db.commit()

    def provision(self, password):
        encoded = password_bytes(password)
        if not encoded or len(password) < 15:
            raise ValueError("Use at least 15 characters and at most 256 UTF-8 bytes.")
        salt = secrets.token_bytes(32)
        digest = password_hash(encoded, salt)
        with self.connect(initialize=True) as db:
            db.execute("INSERT OR REPLACE INTO operator VALUES (1, ?, ?, ?)", (salt, digest, secrets.token_bytes(32)))
            db.execute("DELETE FROM session")
            db.execute("DELETE FROM login_window")

    def revoke(self):
        with self.connect() as db:
            db.execute("UPDATE operator SET epoch = ? WHERE id = 1", (secrets.token_bytes(32),))
            db.execute("DELETE FROM session")
            db.execute("DELETE FROM login_window")

    def provisioned(self):
        if not (self.directory / DATABASE).is_file():
            return False
        with self.connect(readonly=True) as db:
            return db.execute("SELECT 1 FROM operator WHERE id = 1").fetchone() is not None

    def begin_login(self):
        now = int(self.clock())
        with self.connect() as db:
            credentials = db.execute("SELECT salt, password_hash, epoch FROM operator WHERE id = 1").fetchone()
            if credentials is None:
                return None, 0
            limit = db.execute("SELECT ends, attempts FROM login_window WHERE id = 1").fetchone()
            if limit is None or limit[0] <= now:
                ends = now + LOGIN_WINDOW
                db.execute("INSERT OR REPLACE INTO login_window VALUES (1, ?, 1)", (ends,))
            elif limit[1] >= LOGIN_LIMIT:
                return None, limit[0] - now
            else:
                db.execute("UPDATE login_window SET attempts = attempts + 1 WHERE id = 1")
            return credentials, 0

    def issue_session(self, credentials, previous_token):
        token = secrets.token_urlsafe(32)
        now = int(self.clock())
        with self.connect() as db:
            # Invalidate verifications in flight during provisioning or revocation.
            if db.execute("SELECT salt, password_hash, epoch FROM operator WHERE id = 1").fetchone() != credentials:
                return None
            db.execute("DELETE FROM session WHERE expires <= ? OR id = ?", (now, session_key(previous_token)))
            db.execute("DELETE FROM session WHERE id IN (SELECT id FROM session ORDER BY expires DESC, "
                       "rowid DESC LIMIT -1 OFFSET ?)", (SESSION_LIMIT - 1,))
            db.execute("INSERT INTO session VALUES (?, ?)", (session_key(token), now + SESSION_SECONDS))
        return token

    def valid_session(self, token):
        key = session_key(token)
        if key is None:
            return False
        with self.connect(readonly=True) as db:
            return db.execute("SELECT 1 FROM session WHERE id = ? AND expires > ?",
                              (key, int(self.clock()))).fetchone() is not None

    def logout(self, token):
        with self.connect() as db:
            db.execute("DELETE FROM session WHERE id = ?", (session_key(token),))
