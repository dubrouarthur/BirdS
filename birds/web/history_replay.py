"""Short-lived, sealed replay for a chat already saved to the owner's account.

The original producer is the only writer. Other workers can read its numbered SSE
batches or stop it, never run it. An account receipt is not a bearer credential.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import re
import time
from contextlib import suppress

from starlette.requests import ClientDisconnect
from starlette.responses import StreamingResponse

from birds.engine.session import owner_key
from birds.web import account_answer, accounts
from birds.web.live_turns import MAX_TURN_BYTES
from birds.web.workspace import crypto

TTL = 15 * 60
POLL = 4
FLUSH = 16
LEASE = 55  # no endless heartbeat stream if hosting killed a producer
CLIENT_SAVE_GRACE = 2.0  # after final SSE, let a connected browser save its richer copy first
KIND = "chat_replay"


class AccountStream(StreamingResponse):
    """Keep the original ASGI invocation alive through a network disconnect.

    The producer enforces the same turn deadline with or without a reader.
    In particular, do not detach a paid generation after the invocation exits.
    """

    def __init__(self, content, producer, **kwargs):
        super().__init__(content, **kwargs)
        self.producer = producer

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        except ClientDisconnect:
            pass  # ASGI 2.4 reports the disconnect on send
        finally:
            try:
                await self.body_iterator.aclose()
                await asyncio.shield(self.producer)
            except asyncio.CancelledError:
                # The host may cancel this request while the last write is in flight.
                if not self.producer.done():
                    await asyncio.shield(self.producer)
                raise


class Replay:
    def __init__(self, request, member, turn):
        state = request.app.state
        self.store = state.engine["store"]
        self.request, self.member, self.turn = request, member, turn
        self.pending_rev = None
        secret = state.settings.signing_secret
        self.owner = owner_key(secret, member.id)
        digest = hmac.new(secret, f"chat-replay:{member.id}:{turn}".encode(), hashlib.sha256).digest()[:16]
        self.id = base64.b32encode(digest).decode().lower().rstrip("=")

    def allowed(self):
        state = self.request.app.state
        prefs = state.workspace_me(self.request, self.member)
        sync = (prefs or {}).get("sync") or {}
        return sync.get("on") is True or sync.get("history") is True

    def attached(self, cid):
        """A missing first PUT, delete, new turn or changed setting fails closed.

        Never create an account conversation here. Even knowing a receipt id
        doesn't grant access once the matching pending turn has disappeared.
        """
        self.pending_rev = None
        if not self.allowed():
            return False
        cfg = self.request.app.state.workspace
        uid = self.member.id
        row = cfg.store.call("get", uid, {"id": cid})
        conv = crypto.open_(cfg.ring, row["key_id"], crypto.unb64(row["body"]), uid=uid, kind="conv", rid=cid)
        turns = conv.get("turns")
        if conv.get("temp") or conv.get("device"):
            return False
        if not turns or turns[-1].get("role") != "assistant":
            return None  # the first PUT may contain only the question
        # A second reader may already be following this stream while the
        # original worker commits the result. It still needs its last batch.
        if turns[-1].get("status") == "done" and turns[-1].get("completedFrom") == self.turn:
            return True
        # A previous assistant message may still be last during the first
        # PUT of a follow-up. Don't publish to it or mistake it for opt-out.
        last = turns[-1]
        if (last.get("resume") or {}).get("id") != self.turn:
            return None
        if last.get("status") == "error" and (last.get("error") or {}).get("code") == "dropped":
            self.pending_rev = row["rev"]
        return True

    def begin(self, cid):
        if not self.allowed():
            return False
        now = int(time.time())
        self.store.create_session({"tid": self.id, "owner": self.owner, "kind": KIND,
                                   "exp": now + TTL, "cid": cid, "n": 0, "parts": 0, "until": now + LEASE})
        return True

    def valid(self, row):
        return row.get("owner") == self.owner and row.get("kind") == KIND and row["exp"] > time.time()

    def read(self):
        row, _, revoked = self.store.load_session(self.id)
        return row if not revoked and self.valid(row) else None

    def stop(self):
        try:
            row = self.read()
            if row and not row.get("end") and row["until"] > time.time():
                self.store.revoke(self.id)
                return True
        except Exception:  # noqa: BLE001 - a missing or unreadable receipt is not an acknowledgement
            pass
        return False

    def forget(self):
        # If the store itself is down, the short producer lease will lapse.
        with suppress(Exception):
            self.store.revoke(self.id)

    def finish_history(self, live, cid):
        # A failed account write must never invalidate an already sealed replay.
        # Never retry with a new revision. A different writer now owns that chat.
        if not live.stopped and self.pending_rev is not None and self.allowed():
            account_answer.persist(self.request.app.state.workspace, self.member, cid, self.turn, live.frames,
                                   expected_rev=self.pending_rev)

    def publish(self, row, frames, end):
        # A writer interrupted between the immutable part and the CAS can
        # publish that same part later. Don't advance past a different batch.
        part = f"frames-{row['parts']}"
        batch = {"frames": frames, "first": row["n"]}
        if not self.store.put_call(self.owner, self.id, part, batch):
            batch = self.store.get_call(self.owner, self.id, part)
            if batch["first"] != row["n"] or batch["frames"] != frames[:len(batch["frames"])]:
                raise ValueError("unexpected replay batch")

        def append(current):
            if not self.valid(current) or current != row:
                raise ValueError("replay changed")
            return {**row, "parts": row["parts"] + 1, "n": row["n"] + len(batch["frames"]),
                    "until": int(time.time()) + LEASE,
                    "end": end and len(batch["frames"]) == len(frames)}

        return self.store.update_session(self.id, append)

    async def watch(self, live, done, atelier):
        """Bounded checkpoints, never a database write per token. No worker
        thread touches the live buffer. Recheck stop even while a tool is quiet.
        """
        flushed, retries = time.monotonic(), iter((0.3, 0.9, 1.8))
        while True:
            try:
                await asyncio.wait_for(done.wait(), POLL)
            except TimeoutError:
                pass
            end = done.is_set()
            if atelier and atelier.started:
                live.history_id = None
                await asyncio.to_thread(self.forget)
                return  # the separate Git recovery protocol owns this turn
            try:
                row = await asyncio.to_thread(self.read)
                if not row:
                    live.stopped = True
                    live.cancel.set()
                    return
                if live.base or live.size > MAX_TURN_BYTES:
                    await asyncio.to_thread(self.forget)
                    return
                if not end and ((live.saved and live.total == row["n"]) or
                                (live.readers and time.monotonic() - flushed < FLUSH)):
                    if row["until"] < time.time() + LEASE / 2:
                        await asyncio.to_thread(self.store.update_session, self.id,
                                                lambda r: {**r, "until": int(time.time()) + LEASE})
                    continue
                attached = await asyncio.to_thread(self.attached, row["cid"])
                live.saved = bool(attached)
                if attached is None and not row["parts"]:
                    raise ValueError("awaiting first checkpoint")
                if not attached:
                    if end or attached is False:
                        await asyncio.to_thread(self.forget)
                        return
                    continue
                if live.base or (atelier and atelier.started):
                    if atelier and atelier.started:
                        live.history_id = None
                    await asyncio.to_thread(self.forget)
                    return
                frames = live.frames[row["n"]:]
                updated = await asyncio.to_thread(self.publish, row, frames, end)
                if end and not updated["end"]:
                    await asyncio.to_thread(self.publish, updated, live.frames[updated["n"]:], True)
                flushed = time.monotonic()
            except Exception:  # noqa: BLE001 - a missed checkpoint must not interrupt the original stream
                if not end:
                    continue
                # The final frame of a short answer may beat the first browser
                # PUT. Retry storage only, never the model or any of its tools.
                delay = next(retries, None)
                if delay is None:
                    await asyncio.to_thread(self.forget)
                    return
                await asyncio.sleep(delay)
                continue
            if end:
                if self.pending_rev is not None and not live.stopped:
                    # A proxy can drain the entire response after the tab closed.
                    # ASGI reader presence is not proof of a browser save. The
                    # stream and its sealed replay are already available here.
                    if not live.detached_at_finish:
                        await asyncio.sleep(max(0, CLIENT_SAVE_GRACE - (live.clock() - live.ended_at)))
                    with suppress(Exception):
                        await asyncio.to_thread(self.finish_history, live, row["cid"])
                return

    async def follow(self, row, after):
        part, first = 0, 0
        yield ": bird\n\n"
        while row:
            try:
                while part < row["parts"]:
                    batch = await asyncio.to_thread(self.store.get_call, self.owner, self.id, f"frames-{part}")
                    if not batch or batch["first"] != first or not self.valid(row):
                        return
                    for frame in batch["frames"][max(0, after - first):]:
                        yield frame
                    first += len(batch["frames"])
                    part += 1
                if row.get("end") or row["until"] <= time.time():
                    return
                yield ": keep-alive\n\n"
                await asyncio.sleep(POLL)
                row = await asyncio.to_thread(self.read)
                if row and row["parts"] > part and not await asyncio.to_thread(self.attached, row["cid"]):
                    return
            except Exception:  # noqa: BLE001 - end without "final": the reader can retry its exact cursor
                return


def for_request(request, turn, *, start=None):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{22}", turn or ""):
        return None
    try:
        member = accounts.current_user(request)
        store = request.app.state.engine["store"]
        if member and getattr(store, "ring", None):
            replay = Replay(request, member, turn)
            if start is None or replay.begin(start):
                return replay
    except Exception:  # noqa: BLE001 - missing storage leaves the regular live stream available
        pass
    return None


def still_attached(request, live):
    """The local buffer must not outlive the account's permission to replay."""
    try:
        replay = for_request(request, live.id)
        return bool(replay and replay.attached(live.history_id))
    except Exception:  # noqa: BLE001 - including deleted conversations
        return False


def recover(request, turn, after):
    try:
        replay = for_request(request, turn)
        row = replay and replay.read()
        available = row and (after <= row["n"] if row.get("end") else row["until"] > time.time())
        if available and replay.attached(row["cid"]):
            return replay.follow(row, after)
    except Exception:  # noqa: BLE001 - indistinguishable from an unknown turn
        pass
    return None
