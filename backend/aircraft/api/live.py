"""The WebSocket addresses (PROJECT.md section 18.2)."""

import asyncio
import json
from typing import Literal

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from aircraft.api.errors import ApiError, field_path
from aircraft.api.managers import LiveRun, Watcher
from aircraft.api.state import DataFolder, IdInPath, Jobs, Runs
from aircraft.contracts.base import AircraftId
from aircraft.contracts.commands import (
    COMMAND,
    AssistCommand,
    Command,
    ControlCommand,
    ResumeCommand,
    SetSpeedCommand,
)
from aircraft.contracts.events import ErrorReply
from aircraft.rl.jobs import read_job, read_progress

router = APIRouter()

NOT_FOUND, NOT_ALLOWED = 4404, 4403  # close codes from 4000 on are free for our own use
PROGRESS_EVERY_S = 0.5


@router.websocket("/api/runs/{run_id}/live")
async def watch_run(
    socket: WebSocket,
    run_id: IdInPath,
    runs: Runs,
    view: Literal["spectator", "player"] = "spectator",
    aircraft: AircraftId | None = None,
) -> None:
    await socket.accept()
    try:
        run = runs.get(run_id)
    except ApiError as error:
        await _refuse(socket, NOT_FOUND, error.reply)
        return
    if view == "player" and aircraft not in run.humans:
        reply = ErrorReply(
            error="not_allowed", field="aircraft", message="No human flies this aircraft"
        )
        await _refuse(socket, NOT_ALLOWED, reply)
        return

    watcher = Watcher(aircraft if view == "player" else None)
    run.join(watcher)
    sending = asyncio.create_task(_send(socket, watcher))
    listening = asyncio.create_task(_listen(socket, run, watcher))
    try:
        await asyncio.wait({sending, listening}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        run.leave(watcher)
        for task in (sending, listening):
            task.cancel()
        await asyncio.gather(sending, listening, return_exceptions=True)


async def _send(socket: WebSocket, watcher: Watcher) -> None:
    """`send_text` waits when the browser is slow. Meanwhile the mailbox drops old snapshots."""
    while (text := await watcher.mailbox.get()) is not None:
        await socket.send_text(text)
    await socket.close()


async def _listen(socket: WebSocket, run: LiveRun, watcher: Watcher) -> None:
    """Pass on valid commands. An invalid one is answered with an error and otherwise ignored."""
    while True:
        try:
            text = await socket.receive_text()
        except (WebSocketDisconnect, KeyError):  # KeyError: a binary message
            return
        try:
            command = COMMAND.validate_json(text)
        except ValidationError as error:
            first = error.errors()[0]
            _complain(watcher, "invalid_command", first["msg"], field_path(first["loc"]))
            continue
        problem = _not_allowed(command, run, watcher)
        if problem is None:
            run.send(command)
        else:
            _complain(watcher, "not_allowed", problem)


def _not_allowed(command: Command, run: LiveRun, watcher: Watcher) -> str | None:
    """Why this browser may not send this command, or None."""
    if isinstance(command, ControlCommand | AssistCommand):
        if watcher.player is None:
            return "A spectator cannot fly"
        if command.aircraft != watcher.player:
            return "You can only fly your own aircraft"
    if isinstance(command, ResumeCommand) and not run.everybody_is_here():
        return "The run waits for its player"
    if isinstance(command, SetSpeedCommand) and run.humans:
        return "A run with a human stays at speed 1"
    return None


def _complain(watcher: Watcher, error: str, message: str, field: str | None = None) -> None:
    reply = ErrorReply(error=error, field=field, message=message)
    watcher.mailbox.put_important(reply.model_dump_json())


async def _refuse(socket: WebSocket, code: int, reply: ErrorReply) -> None:
    await socket.send_text(reply.model_dump_json())
    await socket.close(code)


@router.websocket("/api/training-jobs/{job_id}/live")
async def watch_training(socket: WebSocket, job_id: IdInPath, data: DataFolder, jobs: Jobs) -> None:
    """Every progress line so far, then new ones as they are written."""
    await socket.accept()
    try:
        read_job(job_id, data)
    except ValueError as error:
        reply = ErrorReply(error="unknown_job", message=str(error))
        await _refuse(socket, NOT_FOUND, reply)
        return

    async def send_progress() -> None:
        sent = 0
        while True:
            jobs.look()
            is_running = read_job(job_id, data).status == "running"  # before reading the lines
            lines = await asyncio.to_thread(read_progress, job_id, data)
            if len(lines) < sent:  # a resumed training has dropped what it does again
                await socket.send_text(json.dumps({"type": "reset"}))
                sent = 0
            for line in lines[sent:]:
                await socket.send_text(json.dumps(line))
            sent = len(lines)
            if not is_running:
                await socket.close()
                return
            await asyncio.sleep(PROGRESS_EVERY_S)

    async def wait_for_goodbye() -> None:
        while (await socket.receive())["type"] != "websocket.disconnect":
            pass  # nothing is accepted here

    tasks = {asyncio.create_task(send_progress()), asyncio.create_task(wait_for_goodbye())}
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
