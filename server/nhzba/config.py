"""Paths and constants. Standard library only."""

import os
import sys
from pathlib import Path

VERSION = "0.2.1"
NAME = "new-hampshire-zoning-variance-navigator"
USER_AGENT = f"{NAME}/{VERSION} (+https://github.com/nhzoninghelp/{NAME})"

# Default politeness: at most one request per second per host; robots.txt Crawl-delay and the
# registry's min_delay_s can only make it slower.
MIN_DELAY_S = 1.0
# Jobs needing more requests than this return an estimate and wait for confirmation.
CONFIRM_THRESHOLD_REQUESTS = 20
# Hosted service (a connector shared by many users): no local files, no long jobs on request,
# a small budget of new requests to town sites per tool call.
HOSTED = os.environ.get("NHZBA_HOSTED") == "1"
HOSTED_FETCH_BUDGET = int(os.environ.get("NHZBA_FETCH_BUDGET", "6"))
REQUEST_TIMEOUT_S = 60
MAX_DOWNLOAD_BYTES = 80 * 1024 * 1024

SERVER_DIR = Path(__file__).resolve().parent.parent          # server/
PLUGIN_ROOT = SERVER_DIR.parent                               # repository root
PUBLIC_REGISTRY_DIR = SERVER_DIR / "registry" / "towns"
TOOLS_DIR = PLUGIN_ROOT / "tools"


def data_dir() -> Path:
    """Where the cache, downloaded files and the reading-tools environment live."""
    base = os.environ.get("CLAUDE_PLUGIN_DATA") or os.environ.get("NHZBA_DATA_DIR")
    p = Path(base) if base else Path.home() / f".{NAME}"
    p.mkdir(parents=True, exist_ok=True)
    return p


def overlay_registry_dirs() -> list:
    """Local registry entries (never published): plugin data dir, plus NHZBA_REGISTRY_DIR."""
    dirs = [data_dir() / "registry"]
    extra = os.environ.get("NHZBA_REGISTRY_DIR")
    if extra:
        dirs.append(Path(extra))
    return [d for d in dirs if d.is_dir()]


def venv_python():
    """Python of the optional reading-tools environment, if it has been set up."""
    if os.environ.get("NHZBA_READING_PYTHON"):  # a container that has the reading tools built in
        return Path(os.environ["NHZBA_READING_PYTHON"])
    venv = data_dir() / "venv"
    exe = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    return exe if exe.exists() else None
