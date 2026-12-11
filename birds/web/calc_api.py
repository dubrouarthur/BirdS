"""Everyday calculator cards: POST /api/calc computes a card again for the values typed in its fields.

No model is called: the values go through the same gate and the same sums as an ask in the chat
(``birds.harness.daily``), so the card always shows what the harness computes.
"""

from __future__ import annotations

from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field


class CalcBody(BaseModel):
    kind: Literal["energy", "heart", "savings", "split", "fuel", "pace"]
    values: dict[str, str] = Field(default_factory=dict, max_length=12)
    lang: Literal["fr", "en"] = "fr"


def register(app, guard_request, check_access, api_error) -> None:
    """Adds POST /api/calc to ``app`` (birds.web.server.create_app)."""

    @app.post("/api/calc")
    def calc_card(body: CalcBody, request: Request) -> dict:
        guard_request(request)
        check_access(request)
        from birds.harness import daily

        if any(len(k) > 16 or len(v) > 24 for k, v in body.values.items()):
            raise api_error(422, "calc_unreadable", "these values are not ones the card can work out")
        got = daily.from_values(body.kind, body.values)
        if got is None:
            raise api_error(422, "calc_unreadable", "these values are not ones the card can work out")
        return {"ok": True, "card": daily.card(got, body.lang)}
