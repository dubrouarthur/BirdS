"""Computer algebra card route: POST /api/algebra recomputes the card for an expression typed in it.

No model is called. The expression goes through the same closed grammar and the same deadline as an ask in the chat
(``birds.harness.algebra``): nothing typed here is ever evaluated as code.
"""

from __future__ import annotations

from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field


class AlgebraBody(BaseModel):
    op: Literal["derive", "integrate", "solve", "factor", "expand", "simplify", "limit", "series"]
    expr: str = Field(min_length=1, max_length=200)
    at: str = Field(default="", max_length=24)
    lo: str = Field(default="", max_length=24)
    hi: str = Field(default="", max_length=24)
    order: int = Field(default=0, ge=0, le=12)
    lang: Literal["fr", "en"] = "fr"


def register(app, guard_request, check_access, api_error) -> None:
    """Adds POST /api/algebra to ``app`` (birds.web.server.create_app)."""

    @app.post("/api/algebra")
    def algebra_card(body: AlgebraBody, request: Request) -> dict:
        guard_request(request)
        check_access(request)
        from birds.harness import algebra

        got = algebra.ask(body.op, body.expr, at=body.at, order=body.order, lo=body.lo, hi=body.hi)
        if got is None:
            raise api_error(422, "algebra_unreadable", "this expression is not one the card can work out")
        card = algebra.run(got, body.lang)
        if card is None:
            raise api_error(422, "algebra_no_result", "no exact result was found in the time allowed")
        return {"ok": True, "card": card}
