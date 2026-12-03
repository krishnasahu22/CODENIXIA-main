"""Manages the optional local MongoDB Community daemon installed for CODENIXIA."""

from __future__ import annotations

import os
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse


def _default_local_mongo_dir() -> Path:
    local_app_data = os.getenv("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / "CODENIXIA" / "mongodb"
    return Path.home() / "AppData" / "Local" / "CODENIXIA" / "mongodb"


def is_local_27017_uri(uri: str) -> bool:
    """Return True if the MongoDB URI targets localhost/127.0.0.1 on port 27017."""
    cleaned = (uri or "").strip()
    if not cleaned.startswith("mongodb://"):
        return False
    try:
        parsed = urlparse(cleaned)
    except Exception:
        return False
    host = (parsed.hostname or "").lower()
    port = parsed.port or 27017
    return host in {"localhost", "127.0.0.1"} and port == 27017


def is_port_open(host: str = "127.0.0.1", port: int = 27017, timeout: float = 0.5) -> bool:
    """Check whether a TCP service is accepting connections on host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def ensure_local_mongod_running(
    uri: str,
    mongo_dir: Path | None = None,
    wait_seconds: float = 10.0,
) -> bool:
    """Start local mongod.exe if URI targets localhost:27017 and port is closed."""
    if not is_local_27017_uri(uri):
        return False
    if is_port_open("127.0.0.1", 27017):
        return True

    base_dir = mongo_dir or _default_local_mongo_dir()
    mongod_exe = base_dir / "bin" / "mongod.exe"
    if not mongod_exe.is_file():
        return False

    data_dir = base_dir / "data"
    log_file = base_dir / "mongod.log"
    data_dir.mkdir(parents=True, exist_ok=True)

    creation_flags = 0
    if os.name == "nt":
        creation_flags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0)
        )

    subprocess.Popen(
        [
            str(mongod_exe),
            "--dbpath",
            str(data_dir),
            "--port",
            "27017",
            "--bind_ip",
            "127.0.0.1",
            "--logpath",
            str(log_file),
            "--logappend",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        creationflags=creation_flags,
        close_fds=True,
    )

    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if is_port_open("127.0.0.1", 27017, timeout=0.3):
            return True
        time.sleep(0.25)
    return is_port_open("127.0.0.1", 27017, timeout=0.5)
