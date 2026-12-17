"""Flush the directory entry of a durably published file."""

import os


def sync_directory(home: str) -> None:
    fd = os.open(home, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
