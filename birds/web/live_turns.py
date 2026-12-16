"""Answers that pick up after a dropped connection (docs/RESUME.md).

A turn of ``/api/chat`` no longer lives in the HTTP response that asked for it: the server runs it in a task of its
own and keeps the events it sends (the SSE ``data:`` frames, already signed and rated) in a ``LiveTurn``, in memory.
The response that started the turn reads them from the first; when the connection drops (a tunnel, Wi-Fi to 4G, a
reload), the page asks ``GET /api/chat/resume?turn=…&after=n`` and reads on from the frame it had, the turn having
gone on meanwhile. Nothing is generated twice: no Wh spent again for a « Réessayer ».

Local registry (see history_replay.py for opted-in account turns): frames are dropped ``KEEP_S`` seconds after
its end; a turn nobody reads for ``GRACE_S`` seconds is stopped (the page is gone: no energy spent for nobody); at
most ``MAX_TURNS`` turns and ``MAX_TURN_BYTES`` per turn (beyond, the frames every reader already has are let go, and
a resume that needs them is answered ``turn_gone``). A temporary chat is never kept (the route does not open one).
The turn id is 128 random bits given to the page that started the turn (``X-Bird-Turn``): all signed-in turns also require the same account to follow or stop them.

On Vercel (fluid compute, one function invocation per request, ``maxDuration`` 300 s), the turn lives in the instance
that started it: a resume that lands on the same instance while it is up reads on; one that lands elsewhere is
answered ``turn_gone`` unless the account has a sealed history replay or a private Atelier receipt
that can recover a saved Git result across instances (atelier_resume.py).
"""

from __future__ import annotations

import asyncio
import secrets
import threading
import time
from collections.abc import AsyncIterator, Callable

MAX_TURNS = 64  # turns kept at once (running and recently ended) per instance
MAX_TURN_BYTES = 8_000_000  # frames kept per turn before the oldest read ones are let go
KEEP_S = 120.0  # an ended turn's frames stay this long for a page that reconnects late
GRACE_S = 45.0  # a turn with no reader for this long is stopped
TURN_ID_CHARS = 22  # secrets.token_urlsafe(16)


class Gone(Exception):
    """The frames a resume asks for are no longer here (ended long ago, trimmed, another instance)."""


class LiveTurn:
    """One running turn's frames. Written and read on the event loop only (``add`` and ``finish`` from the task that
    runs the turn, ``follow`` from the responses that read it)."""

    def __init__(self, tid: str, cancel: threading.Event, clock: Callable[[], float] = time.monotonic):
        self.id = tid
        self.account: str | None = None
        self.history_id: str | None = None  # account history bound to this live id
        self.saved = False  # the account has actually saved this turn's resume id
        self.detached_at_finish = False
        self.stopped = False
        self.cancel = cancel  # the turn's own: set by « Arrêter » (POST /api/chat/cancel) or when nobody reads
        self.clock = clock
        self.frames: list[str] = []
        self.base = 0  # index of frames[0] in the turn's whole sequence (frames let go before it)
        self.size = 0
        self.done = False
        self.ended_at: float | None = None
        self.readers: dict[int, int] = {}  # reader key -> index of the next frame it reads
        self.detached_at: float | None = clock()  # no reader yet: the first one comes with the response
        self.task: asyncio.Task | None = None  # the task that runs the turn (kept referenced)
        self._changed = asyncio.Event()
        self._next_key = 0

    # ---------------------------------------------------------------- writing
    def add(self, frame: str) -> None:
        self.frames.append(frame)
        self.size += len(frame)
        while self.size > MAX_TURN_BYTES and self.frames:
            lowest = min(self.readers.values(), default=self.base + len(self.frames))
            if lowest <= self.base:
                break  # a reader still needs the oldest frame: kept (bounded by the stream it reads anyway)
            self.size -= len(self.frames.pop(0))
            self.base += 1
        self._wake()

    def finish(self) -> None:
        # Snapshot before waking normal readers, which soon disappear too.
        self.detached_at_finish = self._next_key > 0 and not self.readers
        self.done = True
        self.ended_at = self.clock()
        self._wake()

    def _wake(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()

    # ---------------------------------------------------------------- state
    @property
    def total(self) -> int:
        """How many frames the turn has sent so far."""
        return self.base + len(self.frames)

    def abandoned(self, now: float | None = None) -> bool:
        """Running with nobody reading for GRACE_S: the page is gone, the turn can stop."""
        now = self.clock() if now is None else now
        return not self.done and not self.readers and self.detached_at is not None and now - self.detached_at > GRACE_S

    def expired(self, now: float | None = None) -> bool:
        now = self.clock() if now is None else now
        return self.done and self.ended_at is not None and now - self.ended_at > KEEP_S

    # ---------------------------------------------------------------- reading
    async def follow(self, after: int = 0, heartbeat: float = 10.0) -> AsyncIterator[str]:
        """The frames from index ``after`` on, as they come; a comment every ``heartbeat`` seconds of silence (idle
        proxies keep the connection). Raises ``Gone`` when frame ``after`` was let go."""
        if after < self.base or after > self.total:
            raise Gone
        key = self._next_key
        self._next_key += 1
        self.readers[key] = after
        self.detached_at = None
        i = after
        try:
            while True:
                if i < self.base:
                    raise Gone
                while i < self.total:
                    frame = self.frames[i - self.base]
                    i += 1
                    self.readers[key] = i
                    yield frame
                if self.done:
                    return
                changed = self._changed
                try:
                    await asyncio.wait_for(changed.wait(), timeout=heartbeat)
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            self.readers.pop(key, None)
            if not self.readers:
                self.detached_at = self.clock()


class LiveTurns:
    """The turns of this instance, by id."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.turns: dict[str, LiveTurn] = {}

    def sweep(self) -> None:
        now = self.clock()
        for tid in [tid for tid, t in self.turns.items() if t.expired(now)]:
            del self.turns[tid]

    def open(self, cancel: threading.Event) -> LiveTurn | None:
        """A new turn, or None when this instance already keeps MAX_TURNS running ones (the turn then runs as before,
        in its response, without a resume)."""
        self.sweep()
        if len(self.turns) >= MAX_TURNS:
            ended = sorted((t for t in self.turns.values() if t.done), key=lambda t: t.ended_at or 0)
            if not ended:
                return None
            del self.turns[ended[0].id]
        turn = LiveTurn(secrets.token_urlsafe(16), cancel, self.clock)
        self.turns[turn.id] = turn
        return turn

    def get(self, tid: str) -> LiveTurn | None:
        self.sweep()
        return self.turns.get(tid) if isinstance(tid, str) and len(tid) == TURN_ID_CHARS else None

    def cancel(self, tid: str) -> bool:
        """« Arrêter »: the turn stops (its frames stay for KEEP_S, the stop included)."""
        turn = self.get(tid)
        if turn is None or turn.done:
            return False
        turn.stopped = True
        turn.cancel.set()
        return True
