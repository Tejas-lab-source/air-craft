"""The generated message description, and the one command that starts everything."""

import json
import os
import signal
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import psutil  # type: ignore[import-untyped]
import pytest

from aircraft.api.schema import SCHEMA_FILE, build_schema
from aircraft.api.start import API_PORT, PAGE, VITE
from tests.test_server import assert_all_gone, wait_until

ROOT = Path(__file__).parents[2]


def test_the_page_has_the_newest_types() -> None:
    """If this fails: python -m aircraft.cli export-schema, then npm run types in frontend."""
    assert json.loads(SCHEMA_FILE.read_text(encoding="utf-8")) == build_schema()


def test_websocket_messages_are_described_as_well() -> None:
    parts = build_schema()["components"]["schemas"]
    for name in ("Snapshot", "Event", "RunStatus", "SpectatorMessage", "PlayerMessage", "Command"):
        assert name in parts


def answers(address: str) -> bool:
    try:
        with urllib.request.urlopen(address, timeout=2) as reply:
            return bool(reply.status == 200)
    except (urllib.error.URLError, OSError):
        return False


@pytest.mark.slow
@pytest.mark.skipif(not VITE.is_file(), reason="needs: npm ci --prefix frontend")
@pytest.mark.parametrize("way", ["stop", "kill"])
def test_one_command_starts_and_stops_both_parts(way: str) -> None:
    """On Windows through start.cmd, as the owner does it."""
    command = [sys.executable, "-m", "aircraft.cli", "start"]
    flags = 0
    if sys.platform == "win32":
        command = ["cmd", "/c", str(ROOT / "start.cmd")]
        flags = subprocess.CREATE_NEW_PROCESS_GROUP
    process = subprocess.Popen(
        [*command, "--no-browser"],
        cwd=ROOT / "backend",
        creationflags=flags,
        env=os.environ | {"CI": "1"},
    )
    family = [psutil.Process(process.pid)]
    try:
        health = f"http://127.0.0.1:{API_PORT}/api/health"
        wait_until(lambda: answers(health) and answers(f"{PAGE}/simulate"), "both parts", 60)
        family += family[0].children(recursive=True)
        # By command, because Node 24 on Linux calls its process "MainThread".
        assert any(str(VITE) in part.cmdline() for part in family)
        server = next(part for part in family if "aircraft.cli" in part.cmdline())
        if way == "kill":
            server.kill()  # nobody is left to clean up
        elif sys.platform == "win32":
            os.kill(process.pid, signal.CTRL_BREAK_EVENT)
        else:
            for part in family:
                part.send_signal(signal.SIGINT)
        assert_all_gone(family)
    finally:
        for part in family:
            if part.is_running():
                part.kill()
        process.wait()
