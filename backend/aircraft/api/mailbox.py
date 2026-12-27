"""One mailbox for each connected browser, so that a slow one holds up nobody else."""

import asyncio
from collections import deque


class Mailbox:
    """Keeps every event, but only the newest snapshot. The rest stays in the order it came.

    Used only inside the event loop."""

    def __init__(self) -> None:
        self._waiting: deque[tuple[bool, str]] = deque()  # is it a snapshot, and its text
        self._is_closed = False
        self._something = asyncio.Event()

    def put_important(self, text: str) -> None:
        """Events, results and errors. They are never dropped."""
        self._waiting.append((False, text))
        self._something.set()

    def put_snapshot(self, text: str) -> None:
        """Replaces a snapshot that has not been sent yet."""
        old = next((entry for entry in self._waiting if entry[0]), None)
        if old is not None:
            self._waiting.remove(old)
        self._waiting.append((True, text))
        self._something.set()

    def close(self) -> None:
        """Nothing more will come. What is inside is still delivered."""
        self._is_closed = True
        self._something.set()

    async def get(self) -> str | None:
        """The next message, or None at the end."""
        while not self._waiting:
            if self._is_closed:
                return None
            self._something.clear()
            await self._something.wait()
        return self._waiting.popleft()[1]
