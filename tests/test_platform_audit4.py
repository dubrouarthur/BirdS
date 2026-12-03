"""Plateforme (audit 4) : le serveur ne gèle pas pendant la résolution d'un point d'accès, accepte HEAD, et un
fil de chat qui finit après la fermeture de sa boucle ne lève rien."""

import asyncio
import re
import socket
import time

import httpx
from fastapi.testclient import TestClient

import test_quota_api as T


def test_a_slow_endpoint_resolution_never_freezes_health(monkeypatch):
    def slow(*a, **k):
        time.sleep(1.2)  # un résolveur lent : le nom d'hôte est choisi par le visiteur
        raise socket.gaierror("slow")

    app, _, _ = T.make(messages=5, allow_user_endpoint=True)
    monkeypatch.setattr(socket, "getaddrinfo", slow)
    mine = {"X-Bird-Mode": "user", "X-Bird-Endpoint": "https://abc.endpoints.huggingface.cloud"}

    async def main():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:

            async def chat():
                return (await c.post("/api/chat", json=T.MSG, headers=mine)).status_code

            async def health():
                await asyncio.sleep(0.2)
                t = time.perf_counter()
                r = await c.get("/api/health")
                return r.status_code, time.perf_counter() - t

            return await asyncio.gather(chat(), health())

    _, (code, took) = asyncio.run(main())
    assert code == 200
    assert took < 0.6, took  # avant : 2,09 s, le temps de la résolution de l'autre visiteur


def test_head_is_answered_like_get():
    app, _, _ = T.make(messages=5)
    c = TestClient(app)
    assert c.head("/").status_code == 200
    assert c.head("/api/health").status_code == 200
    m = re.search(r"/static/v/[0-9a-f]+/app\.js", c.get("/").text)
    assert m, "versioned app.js"
    assert c.get(m.group(0)).status_code == 200
    assert c.head(m.group(0)).status_code == 200  # avant : 404 (la requête tombait sur le montage /static)
    if c.get("/a-propos/").status_code == 200:
        assert c.head("/a-propos/").status_code == 200

