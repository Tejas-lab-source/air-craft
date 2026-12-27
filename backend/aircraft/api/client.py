"""A small test client. It uses the server exactly as the browser will: REST, then a WebSocket."""

import json
import time
import urllib.error
import urllib.request
from typing import Any

from websockets.sync.client import ClientConnection, connect

Reply = dict[str, Any]


def ask(port: int, method: str, path: str, body: object = None) -> Reply:
    """One REST request. An error reply of the server becomes a ValueError with its message."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            reply: Reply = json.loads(answer.read() or "null")
            return reply
    except urllib.error.HTTPError as error:
        details = json.loads(error.read())
        raise ValueError(f"{error.code} {details['error']}: {details['message']}") from error
    except urllib.error.URLError as error:
        raise ValueError(
            f"No server on port {port}. Start it first: python -m aircraft.cli serve"
        ) from error


def watch_live(preset_id: str, seconds: float, speed: float, play: str | None, port: int) -> None:
    """Start a run, print live data once a second, and stop the run."""
    pilots = {name: {"type": "human" if name == play else "rules"} for name in ("A", "B")}
    request = {"scenario_id": preset_id, "seed": 42, "speed": speed, "pilots": pilots}
    run_id = ask(port, "POST", "/api/runs", request)["run_id"]
    print(f"Started run {run_id}")
    view = f"view=player&aircraft={play}" if play else "view=spectator"
    with connect(f"ws://127.0.0.1:{port}/api/runs/{run_id}/live?{view}") as socket:
        received = _print_messages(socket, seconds, play)
        socket.send(json.dumps({"type": "stop"}))
        for text in socket:  # until the server closes the connection
            _print_message(json.loads(text))
    print(f"Received {received} snapshots in {seconds:g} s")
    print(f"Result: {json.dumps(ask(port, 'GET', f'/api/runs/{run_id}')['result'])[:300]}...")
    print(f"Recording: python -m aircraft.cli replay {run_id}")


def _print_messages(socket: ClientConnection, seconds: float, play: str | None) -> int:
    end = time.monotonic() + seconds
    received = input_seq = 0
    next_print = next_command = 0.0
    while (now := time.monotonic()) < end:
        if play and now >= next_command:
            # A gentle right turn. Sent again and again, because silence levels the wings.
            input_seq += 1
            next_command = now + 0.1
            command = {"type": "assist", "aircraft": play, "input_seq": input_seq}
            socket.send(json.dumps(command | {"bank_deg": 30, "climb_mps": 5, "speed_mps": 260}))
        try:
            message = json.loads(socket.recv(timeout=0.05))
        except TimeoutError:
            continue
        if message.get("type") in ("state", "player_state"):
            received += 1
            if now < next_print:
                continue
            next_print = now + 1
        _print_message(message)
    return received


def _print_message(message: Reply) -> None:
    kind = message.get("type")
    if kind == "state":
        jets = [_describe(jet, jet["contacts"]) for jet in message["aircraft"]]
        print(f"{message['sim_time_s']:7.1f} s  " + "  |  ".join(jets))
    elif kind == "player_state":
        jet = _describe(message["own"], message["contacts"])
        print(f"{message['sim_time_s']:7.1f} s  {jet}")
    else:
        print(f"           {json.dumps(message)}")


def _describe(jet: Reply, contacts: list[Reply]) -> str:
    seen = "+".join(contact["source"] for contact in contacts) or "nothing"
    return (
        f"{jet['id']}: {jet['alt_m']:.0f} m, heading {jet['heading_deg']:5.1f}, "
        f"{jet['speed_mps']:.0f} m/s, sees {seen}"
    )
