"""Monthly admission and content-free usage receipts for hosted chat."""
from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from uuid import UUID, uuid4, uuid5

logger = logging.getLogger(__name__)


def exhausted(offer):
    """Only a verified, exhausted allowance can stop the default hosted model.

    An unavailable/unpublished plan is not a zero balance. Paid model and VM
    entitlements still require their own positive authorisation in all cases.
    """
    return offer is not None and offer["remaining_micros"] == 0


def require_balance(offer, error):
    if exhausted(offer):
        from .cloud_pricing import public_usage

        raise error(429, "monthly_limit_reached", "Monthly allowance used up.",
                    headers={"Cache-Control": "private, no-store"}, cloud_usage=public_usage(offer))


def rate_id(key: str) -> str:
    # The dedicated endpoint and the provider route have separate prices.
    # An unknown model never inherits another's cost.
    return {"bird-35b": "bird35", "bird-35b-fast": "bird35", "bird-35b-factory": "bird-factory"}.get(key, key)


def monthly_rate(offer, uid, model):
    """Only a verified price for this person and this route replaces the legacy counters."""
    return bool(offer and offer.get("uid") == uid and rate_id(model) in offer.get("rates", {}))


class ChatMeter:
    def __init__(self, uid, model, previous=None):
        self.uid = uid
        self.model = model
        # Only state verified AND bound by the server's signed continuation path is passed in.
        # The reference is deliberately unrelated to the secret /api/chat/resume handle.
        self.ref = (previous or {}).get("cloud_ref") or {
            "ref": uuid4().hex, "started_at": datetime.now(UTC).isoformat()
        }
        # The segment number travels only inside the signed continuation, never
        # in the billing payload. Old continuations start a new sequence at zero.
        self.segment = (previous or {}).get("cloud_segment", 0)
        self.counts = {}
        self.unmeasured_suggestions = False
        self.image_lock = threading.Lock()
        self.image_cost = self.image_amount = self.images = self.unknown = 0
        self.has_receipt = self.suspended = self.failed = False

    def observe(self, event):
        kind = event.get("type")
        if kind == "error":
            self.failed = True
        if kind != "usage":
            return
        self.has_receipt = True
        # A second generation for suggestions can replace the answer's receipt with
        # a cumulative *estimate*. Keep only the already measured part on that route.
        key = event.get("model_id") or self.model
        self.unmeasured_suggestions = bool(
            self.counts and key == self.model and not event.get("model_switched")
            and event.get("tokens_kind") == "estimated" and isinstance(event.get("nextsteps"), dict)
        )
        if self.unmeasured_suggestions:
            return
        self.counts = {}  # Cumulative exact receipts replace the previous counts, never sum them.
        if isinstance(key, str):
            self.model = key
        values = {k: event.get(k) for k in ("prompt_tokens", "completion_tokens")}
        if (event.get("tokens_kind") == "counted" and not event.get("model_switched")
                and all(type(n) is int and 0 <= n < 2**53 for n in values.values())):
            cached = event.get("cached_tokens")
            if cached is not None:
                if type(cached) is not int or not 0 <= cached <= values["prompt_tokens"]:
                    return
                values["cached_tokens"] = cached
            self.counts = values  # cached and reasoning tokens are subsets of these numbers

    def observe_image(self, ep, **data):
        # One validated provider output. A scan attached to a model request is
        # already in prompt_tokens and never passes through this callback.
        from .image_costs import estimate_image_cost
        cost = estimate_image_cost(ep, **data)
        with self.image_lock:
            self.images += 1
            if cost is None:
                self.unknown += 1
            else:
                self.image_cost += cost.cost_usd_micros
                self.image_amount += cost.amount_micros

    def signed_fields(self):
        self.suspended = True
        return {"cloud_ref": self.ref, "cloud_segment": self.segment + 1}

    def finish(self, rpc, finished):
        payload = {"uid": self.uid, "model_id": rate_id(self.model), **self.ref}
        if self.images:
            # Send the actual debit even for a custom rate matching the historical
            # 6× default. Only legacy receipts use the database fallback.
            payload.update(images=self.images, image_unknown=self.unknown, image_cost_micros=self.image_cost,
                           image_amount_micros=self.image_amount)
        # A signed continuation may already be with the client when its worker
        # is cancelled. An incomplete receipt would consume the continuation's
        # reference and prevent its cumulative token receipt from being recorded.
        if self.suspended and not self.has_receipt:
            if not self.images:
                return  # signed continuation carries the cumulative token counters
            # Preserve the main reference for cumulative tokens. A retry of this
            # same segment must reuse the image receipt even on another worker.
            payload["ref"] = uuid5(UUID(self.ref["ref"]), f"bird:images:{self.segment}").hex
        elif finished and not self.failed:
            payload.update(self.counts)
        try:
            result = rpc("bird_cloud_usage", {"op": "record", "p": payload})
            if (self.unmeasured_suggestions and "prompt_tokens" in payload and isinstance(result, dict)
                    and result.get("ok") is True and (result.get("recorded") is True or result.get("reason") == "duplicate")):
                # The SQL ledger marks an unmeasured generation by absent counts.
                # It contributes neither tokens nor images. A signed retry always
                # reuses this reference, even if the second write alone was lost.
                partial = {"uid": self.uid, "model_id": payload["model_id"], "started_at": self.ref["started_at"],
                           "ref": uuid5(UUID(self.ref["ref"]), "bird:suggestions").hex}
                result = rpc("bird_cloud_usage", {"op": "record", "p": partial})
            if isinstance(result, dict) and result.get("ok") is True:
                return
        except Exception:  # noqa: BLE001 - analytics cannot alter the answer or expose upstream response data
            pass
        logger.warning("bird_cloud_usage unavailable")
