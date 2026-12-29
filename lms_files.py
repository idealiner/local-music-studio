"""Publish complete files atomically, tolerating brief Windows reader locks."""
import os
from pathlib import Path
import time


def publish(temporary, destination):
    temporary, destination = Path(temporary), Path(destination)
    deadline = time.monotonic() + 2
    while True:
        try:
            temporary.replace(destination)
            return
        except PermissionError:
            if os.name != 'nt' or time.monotonic() >= deadline:
                raise
            time.sleep(.02)
