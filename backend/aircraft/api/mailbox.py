"""One mailbox for each connected browser, so that a slow one holds up nobody else."""

import asyncio
from collections import deque


class Mailbox:
    """Keeps every event, but only the newest snapshot. Used only inside the event loop."""

    def __init__(self) -> None:
        self._important: deque[str] = deque()
        self._snapshot: str | None = None
        self._is_closed = False
        self._something = asyncio.Event()

    def put_important(self, text: str) -> None:
        """Events, results and errors. They are never dropped."""
        self._important.append(text)
        self._something.set()

    def put_snapshot(self, text: str) -> None:
        """Replaces a snapshot that has not been sent yet."""
        self._snapshot = text
        self._something.set()

    def close(self) -> None:
        """Nothing more will come. What is inside is still delivered."""
        self._is_closed = True
        self._something.set()

    async def get(self) -> str | None:
        """The next message, or None at the end."""
        while True:
            if self._important:
                return self._important.popleft()
            if self._snapshot is not None:
                text, self._snapshot = self._snapshot, None
                return text
            if self._is_closed:
                return None
            self._something.clear()
            await self._something.wait()
