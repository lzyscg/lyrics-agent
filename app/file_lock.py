"""Small cross-platform exclusive file lock used by local persistence paths."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


@contextmanager
def exclusive_file_lock(
    path: Path,
    *,
    platform: str | None = None,
) -> Iterator[None]:
    """Hold an exclusive lock on ``path`` for one process-wide critical section.

    POSIX uses ``fcntl.flock``. Windows does not ship ``fcntl``; its CRT
    ``msvcrt.locking`` API locks one byte, so the lock file is seeded with a
    byte before acquiring that region. ``platform`` is injectable for the
    import/backend regression test and defaults to the host platform.
    """

    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if (platform or os.name) == "nt":
            _lock_windows(descriptor)
            try:
                yield
            finally:
                _unlock_windows(descriptor)
        else:
            import fcntl

            fcntl.flock(descriptor, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def _lock_windows(descriptor: int) -> None:
    import msvcrt

    _ensure_lock_byte(descriptor)
    os.lseek(descriptor, 0, os.SEEK_SET)
    msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)


def _unlock_windows(descriptor: int) -> None:
    import msvcrt

    os.lseek(descriptor, 0, os.SEEK_SET)
    msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)


def _ensure_lock_byte(descriptor: int) -> None:
    if os.fstat(descriptor).st_size >= 1:
        return
    os.lseek(descriptor, 0, os.SEEK_SET)
    os.write(descriptor, b"\0")
    os.fsync(descriptor)
