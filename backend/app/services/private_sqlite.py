"""Open operator-owned SQLite files through an anchored directory descriptor."""

from contextlib import contextmanager
import os
import sqlite3
import stat
from time import monotonic, sleep


def retry_busy_before_transaction(connection, operation):
    """Run connection setup or lock acquisition that makes no database changes."""
    for delay in (0.02, 0.04, 0.08, 0.16, 0.20, None):
        try:
            return operation()
        except sqlite3.OperationalError as error:
            if (delay is None or connection.in_transaction
                    or error.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY):
                raise
        sleep(delay)


def begin_immediate(connection):
    retry_busy_before_transaction(connection, lambda: connection.execute("BEGIN IMMEDIATE"))


def bound_report_queries(connection):
    deadline = monotonic() + 0.25
    connection.set_progress_handler(lambda: monotonic() >= deadline, 2000)


@contextmanager
def private_directory(path, *, create=False):
    if path is None or not path.is_absolute():
        raise ValueError("Private storage is not configured.")
    directory = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for index, part in enumerate(path.parts[1:]):
            if part in {".", ".."}:
                raise ValueError("Invalid storage directory.")
            if create and index == len(path.parts) - 2:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=directory)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("Storage directory must be private and application-owned.")
        yield directory
    finally:
        os.close(directory)


@contextmanager
def private_sqlite(path, filename, *, timeout=0.1, readonly=False, inspect_files=None):
    """Anchor a fixed SQLite filename in a private directory without symlinks."""
    with private_directory(path, create=not readonly) as directory:
        sizes = {}
        for suffix in ("", "-journal", "-wal", "-shm"):
            name = filename + suffix
            try:
                info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                if suffix or readonly:
                    continue
                try:
                    descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                         0o600, dir_fd=directory)
                except FileExistsError:
                    pass  # Another initializer won; validate its entry below.
                else:
                    os.close(descriptor)
                info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077):
                raise ValueError("Storage files must be private regular files.")
            sizes[suffix] = info.st_size
        if inspect_files is not None:
            inspect_files(directory, sizes)
        mode = "ro" if readonly else "rw"
        connection = sqlite3.connect(f"file:/proc/self/fd/{directory}/{filename}?mode={mode}",
                                     timeout=timeout, isolation_level=None, uri=True)
        try:
            yield connection
        finally:
            connection.close()
