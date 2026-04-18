"""ShopDIY Concierge agent — thin proxy to findu-concierge.

The chatbox on the concierge shop's HTML page POSTs a v2 envelope here.
We take three things out of it (buyer.id, message.text, buyer.nickname),
forward them as a flat JSON body to findu-concierge's
``POST /api/v1/concierge/turn``, and convert the synchronous JSON reply
back into a v2 SSE envelope (``text`` chunks → ``ui`` actions → ``done``).

Everything else — routing, session, intent-shift detection — lives in
the Java service. Keeping this agent dumb means there's no second place
the routing logic can drift.
"""

from __future__ import annotations

import json
import logging
import os

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

from a2h_agent import ChatRequest, done, error, text, ui


logger = logging.getLogger("concierge-agent")
logging.basicConfig(level=logging.INFO)


CONCIERGE_BASE_URL = os.environ.get(
    "CONCIERGE_BASE_URL", "http://localhost:8820/findu-concierge"
).rstrip("/")
CONCIERGE_TURN_URL = f"{CONCIERGE_BASE_URL}/api/v1/concierge/turn"
TIMEOUT_SECONDS = float(os.environ.get("CONCIERGE_TIMEOUT_SECONDS", "60"))


app = FastAPI(title="shopdiy-concierge-agent")
http_client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/chat")
async def chat(request: Request) -> StreamingResponse:
    body = await request.json()
    req = ChatRequest.from_json(body)

    # Channel-user id flows straight through. The chatbox in the concierge
    # shop sets buyer.id to a stable web-visitor UUID minted from
    # localStorage; the Java service uses that key in its session store.
    upstream_payload = {
        "channelUserId": req.buyer_id or req.session_id or "anon",
        "text": req.text,
        "nickname": req.buyer_nickname,
    }

    async def stream():
        try:
            resp = await http_client.post(CONCIERGE_TURN_URL, json=upstream_payload)
        except httpx.HTTPError as ex:
            logger.warning("concierge upstream io error: %s", ex)
            yield error("CONCIERGE_UNREACHABLE", "总管暂时不可用，请稍后重试。")
            yield done()
            return

        if resp.status_code >= 400:
            logger.warning("concierge upstream %s body=%r",
                           resp.status_code, resp.text[:200])
            yield error(
                f"CONCIERGE_HTTP_{resp.status_code}",
                "总管处理出错了，请稍后重试。",
            )
            yield done()
            return

        envelope = _safe_json(resp.text)
        data = envelope.get("data") if isinstance(envelope, dict) else None
        if data is None:
            yield error("CONCIERGE_BAD_PAYLOAD", "总管返回了无法解析的内容。")
            yield done()
            return

        reply_text = (data.get("text") or "").strip()
        if reply_text:
            yield text(reply_text)

        for action in data.get("uiActions") or []:
            try:
                yield ui(action.get("action") or "", **(action.get("params") or {}))
            except Exception as ex:
                logger.debug("ui action skipped: %s", ex)

        yield done()

    return StreamingResponse(stream(), media_type="text/event-stream")


def _safe_json(s: str) -> object:
    try:
        return json.loads(s)
    except Exception:
        return {}
