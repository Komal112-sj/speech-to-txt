"""Real-time streaming transcription over WebSocket.

Browser  --(binary audio chunks, webm/opus)-->  /ws/transcribe  --(proxy)-->  Deepgram Nova-3 (language=multi)
Browser  <--(JSON {type:"transcript", text, is_final, languages})--  server  <--  Deepgram results

The API key stays on the server; the browser never sees it.
Client control messages (JSON text frames): {"type": "stop"} -> flush remaining audio and finish.
"""
import asyncio
import json
import logging
from urllib.parse import urlencode

import websockets
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .. import config

log = logging.getLogger("stt.stream")
router = APIRouter(tags=["streaming"])


@router.get("/api/config")
def client_config():
    """Tells the frontend which engines are available."""
    return {
        "server_engine_available": bool(config.DEEPGRAM_API_KEY),
        "server_engine": f"Deepgram {config.DEEPGRAM_MODEL} (multilingual)",
    }


def _upstream_url() -> str:
    params = {
        "model": config.DEEPGRAM_MODEL,
        "language": "multi",        # code-switching: Hindi + English (and more) in one stream
        "interim_results": "true",  # partial words while the user is still speaking
        "smart_format": "true",
        "punctuate": "true",
        "endpointing": "300",       # ms of silence before a phrase is finalised
    }
    return f"{config.DEEPGRAM_URL}?{urlencode(params)}"


def _parse_result(raw: str | bytes) -> dict | None:
    """Turn a Deepgram 'Results' message into our compact client message."""
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if data.get("type") != "Results":
        return None
    alts = (data.get("channel") or {}).get("alternatives") or []
    if not alts:
        return None
    alt = alts[0]
    text = (alt.get("transcript") or "").strip()
    if not text:
        return None
    langs: list[str] = []
    for w in alt.get("words") or []:
        lang = w.get("language")
        if lang and lang not in langs:
            langs.append(lang)
    return {
        "type": "transcript",
        "text": text,
        "is_final": bool(data.get("is_final")),
        "languages": langs or alt.get("languages") or [],
    }


@router.websocket("/ws/transcribe")
async def transcribe(client: WebSocket):
    await client.accept()

    if not config.DEEPGRAM_API_KEY:
        await client.send_json({
            "type": "error",
            "message": "Server engine is not configured (set DEEPGRAM_API_KEY). Use the Browser engine instead.",
        })
        await client.close(code=1011)
        return

    try:
        upstream = await websockets.connect(
            _upstream_url(),
            additional_headers={"Authorization": f"Token {config.DEEPGRAM_API_KEY}"},
            open_timeout=10,
            max_size=2**22,
        )
    except websockets.InvalidStatus as exc:
        code = exc.response.status_code
        hint = " - check DEEPGRAM_API_KEY" if code in (401, 403) else ""
        await client.send_json({"type": "error", "message": f"Speech service rejected the connection (HTTP {code}){hint}."})
        await client.close(code=1011)
        return
    except (OSError, asyncio.TimeoutError, websockets.WebSocketException) as exc:
        log.warning("Upstream connection failed: %s", exc)
        await client.send_json({"type": "error", "message": "Could not reach the speech service."})
        await client.close(code=1011)
        return

    await client.send_json({"type": "ready"})

    async def client_to_upstream():
        """Forward audio; translate a stop request into Deepgram's CloseStream."""
        while True:
            msg = await client.receive()
            if msg["type"] == "websocket.disconnect":
                return
            if msg.get("bytes"):
                await upstream.send(msg["bytes"])
            elif msg.get("text"):
                try:
                    ctrl = json.loads(msg["text"])
                except ValueError:
                    continue
                if ctrl.get("type") == "stop":
                    # Deepgram flushes the final results, then closes the socket.
                    await upstream.send(json.dumps({"type": "CloseStream"}))

    async def upstream_to_client():
        async for raw in upstream:
            out = _parse_result(raw)
            if out:
                await client.send_json(out)

    to_up = asyncio.create_task(client_to_upstream())
    to_client = asyncio.create_task(upstream_to_client())
    try:
        done, pending = await asyncio.wait({to_up, to_client}, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        for t in done:
            exc = t.exception()
            if exc and not isinstance(exc, (WebSocketDisconnect, websockets.ConnectionClosed)):
                log.warning("Stream error: %s", exc)
        if to_client in done:
            # Upstream finished (after stop, or it closed on us): tell the browser and close.
            try:
                await client.send_json({"type": "closed"})
                await client.close()
            except (RuntimeError, WebSocketDisconnect):
                pass
    finally:
        await upstream.close()
