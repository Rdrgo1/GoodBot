"""Serialize GoodBot inference requests across the CLI and development supervisor."""

import fcntl
import os
from contextlib import contextmanager

import GoodBotHands as hands


@contextmanager
def inference_slot():
    """Claim the local inference slot or fail immediately when it is busy."""
    fd = os.open(hands.LOG_DIR / 'inference.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
