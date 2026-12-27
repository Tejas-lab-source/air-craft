"""Child processes that never outlive their parent.

A server that is stopped normally ends its children itself. But it may also crash or be killed, and
then nobody is left to do it. So every child watches its parent, on Windows and Linux alike.
A child may have workers of its own, such as the flights of a training. They end with it.
"""

import multiprocessing
import os
import signal
import sys
import threading
from collections.abc import Callable
from multiprocessing.connection import wait
from multiprocessing.context import SpawnProcess
from typing import Any

import psutil  # type: ignore[import-untyped]


def start_child(work: Callable[..., None], *arguments: Any) -> SpawnProcess:  # noqa: ANN401
    """Run `work` in a new process. Only plain data can be passed, because Windows needs that."""
    process = multiprocessing.get_context("spawn").Process(
        target=_run, args=(work, arguments), daemon=False
    )
    process.start()
    return process


def end_child(process: SpawnProcess, patience_s: float) -> None:
    """Give it some time to finish by itself, then end it together with its own workers."""
    process.join(patience_s)
    if process.is_alive() and process.pid is not None:
        _end_workers(process.pid)
        process.kill()
        process.join()


def watch_parent() -> None:
    """End this process as soon as its parent is gone. For workers that somebody else starts."""
    threading.Thread(target=_end_with_parent, daemon=True).start()


def _run(work: Callable[..., None], arguments: tuple[Any, ...]) -> None:
    _ignore_ctrl_c()
    watch_parent()
    work(*arguments)


def _ignore_ctrl_c() -> None:
    """Ctrl+C reaches every process of a console. Only the server shall react to it: it then asks
    its children to stop properly. Workers of this process inherit the setting."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if sys.platform == "win32":
        import ctypes

        signal.signal(signal.SIGBREAK, signal.SIG_IGN)
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, True)


def _end_with_parent() -> None:
    parent = multiprocessing.parent_process()
    if parent is not None:
        wait([parent.sentinel])  # returns when the parent is gone, whatever the reason
        _end_workers(os.getpid())
        os._exit(1)


def _end_workers(pid: int) -> None:
    try:
        workers = psutil.Process(pid).children(recursive=True)
    except psutil.Error:
        return  # it is gone already
    for worker in workers:
        try:
            worker.kill()
        except psutil.Error:
            pass  # it ended in this moment
