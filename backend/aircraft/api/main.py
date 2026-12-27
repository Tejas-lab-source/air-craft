"""The API server: puts the parts together and starts them."""

import asyncio
import platform
import socket
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from aircraft.api import live
from aircraft.api.errors import add_error_handlers
from aircraft.api.managers import JobManager, RunManager
from aircraft.api.routes import comparisons, models, recordings, rewards, runs, scenarios, training
from aircraft.api.state import Jobs
from aircraft.contracts.api import Health
from aircraft.storage.files import DATA_FOLDER

HOST = "127.0.0.1"  # only this computer. There is no login, so this must never change
SEND_BUFFER_BYTES = 16384  # about 20 snapshots
FRONTEND_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")


class OnlyOurPages:
    """Refuses requests that a page of another website makes.

    CORS alone is not enough: it does not cover WebSockets, and it lets some POST requests through.
    Programs that are not browsers send no Origin, and they are welcome.
    """

    def __init__(self, app: ASGIApp, origins: tuple[str, ...]) -> None:
        self._app = app
        self._origins = {origin.encode() for origin in origins}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            headers = dict(scope["headers"])
            origin = headers.get(b"origin")
            own_page = b"http://" + headers.get(b"host", b"")  # such as the API description page
            if origin is not None and origin not in self._origins and origin != own_page:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await send({"type": "http.response.start", "status": 403, "headers": []})
                    await send({"type": "http.response.body", "body": b"Unknown origin"})
                return
        await self._app(scope, receive, send)


def create_app(data_folder: Path = DATA_FOLDER) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.data_folder = data_folder
        app.state.runs = RunManager(data_folder)
        app.state.jobs = JobManager(data_folder)
        yield
        # Both wait for other processes, so they must not block each other or the event loop.
        await asyncio.gather(
            asyncio.to_thread(app.state.runs.shut_down),
            asyncio.to_thread(app.state.jobs.shut_down),
        )

    app = FastAPI(title="Air-Craft", version="1", lifespan=lifespan)
    add_error_handlers(app)
    app.include_router(scenarios.router)
    app.include_router(runs.router)
    app.include_router(recordings.router)
    app.include_router(models.router)
    app.include_router(training.router)
    app.include_router(rewards.router)
    app.include_router(comparisons.router)
    app.include_router(live.router)

    @app.get("/api/health")
    async def health(jobs: Jobs) -> Health:
        names = ("jsbsim", "fastapi", "pydantic")
        versions = {name: version(name) for name in names}
        versions["python"] = platform.python_version()
        return Health(status="ok", versions=versions, busy=jobs.busy)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=FRONTEND_ORIGINS,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(OnlyOurPages, origins=FRONTEND_ORIGINS)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    return app


def open_socket(port: int) -> socket.socket:
    """The operating system can store megabytes for a slow browser. That would be a picture from a
    minute ago, and we could not drop it any more. A small buffer keeps the waiting snapshots here,
    where the mailbox replaces old ones. Every connection inherits the setting."""
    # Named as TCP, because Python then sends small messages at once. Otherwise some of them wait
    # 40 ms for the next one, which a player feels.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SEND_BUFFER_BYTES)
    if sys.platform != "win32":  # on Windows it would let two servers share one port
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind((HOST, port))
    except OSError as error:
        listener.close()
        raise ValueError(f"Port {port} cannot be used. Is the server running already?") from error
    return listener


def make_server(port: int, data_folder: Path = DATA_FOLDER) -> uvicorn.Server:
    """One worker process, because runs are kept in memory and several workers do not share it."""
    config = uvicorn.Config(
        create_app(data_folder),
        host=HOST,
        port=port,
        workers=1,
        ws_max_size=65536,
        timeout_graceful_shutdown=2,  # do not wait for browsers that stay connected
        log_level="warning",
    )
    return uvicorn.Server(config)


def serve(port: int) -> None:
    with open_socket(port) as listener:
        serve_on(port, listener)


def serve_on(port: int, listener: socket.socket) -> None:
    """Run until Ctrl+C."""
    print(f"Air-Craft server: http://{HOST}:{port}/api/health")
    print(f"All addresses:    http://{HOST}:{port}/docs")
    print("Stop it with Ctrl+C. Runs and training jobs stop as well.")
    try:
        make_server(port).run([listener])
    except KeyboardInterrupt:
        pass  # Ctrl+C is the normal way to stop, and everything has been cleaned up
    print("Stopped.")
