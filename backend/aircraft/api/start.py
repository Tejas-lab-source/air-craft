"""Start the server and the web page together, with one command."""

import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from multiprocessing.context import SpawnProcess
from pathlib import Path

from aircraft.api.main import open_socket, serve_on
from aircraft.simulation.children import end_child, start_child

API_PORT = 8000  # the page expects the server here
PAGE = "http://127.0.0.1:5173"
FRONTEND = Path(__file__).parents[3] / "frontend"
VITE = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"
OLDEST_NODE = 22


def start_all(open_browser: bool) -> None:
    """Both parts stop together, whatever ends first: Ctrl+C, a crash or a closed window."""
    node = _find_node()
    if not VITE.is_file():
        raise ValueError(f"The page is not installed. Run once: npm ci --prefix {FRONTEND}")
    with open_socket(API_PORT) as listener:  # first, so that a second start fails at once
        page = start_child(_run_page, node)
        threading.Thread(target=_announce, args=(page, open_browser), daemon=True).start()
        try:
            serve_on(API_PORT, listener)
        finally:
            end_child(page, patience_s=0)


def _find_node() -> str:
    node = shutil.which("node")
    if node is None:
        raise ValueError("Node.js is not installed. Get the LTS version from https://nodejs.org")
    text = subprocess.run([node, "--version"], capture_output=True, text=True, check=True).stdout
    if int(text.strip().removeprefix("v").split(".")[0]) < OLDEST_NODE:
        raise ValueError(f"Node.js {text.strip()} is too old. Version {OLDEST_NODE} is needed")
    return node


def _run_page(node: str) -> None:
    """Runs in its own process, which ends Node when the server is gone.

    It shows the finished page and not the one for development: that one is slower, and its tools
    never forget a closed 3D view, so the memory would grow.

    Node is started directly: npm on Windows is a batch file, which asks a question on Ctrl+C.
    """
    for work in (["build", "--logLevel", "error"], ["preview"]):
        command = [node, str(VITE), *work]
        subprocess.run(command, cwd=FRONTEND, check=True, stdin=subprocess.DEVNULL)


def _announce(page: SpawnProcess, open_browser: bool) -> None:
    while page.is_alive():
        try:
            urllib.request.urlopen(PAGE, timeout=1).close()
        except (urllib.error.URLError, OSError):
            time.sleep(0.2)
            continue
        print(f"\nThe page is ready: {PAGE}/simulate\n", flush=True)
        if open_browser:
            webbrowser.open(f"{PAGE}/simulate")
        return
    print("\nThe page did not start; the reason is above. Press Ctrl+C.\n", flush=True)
