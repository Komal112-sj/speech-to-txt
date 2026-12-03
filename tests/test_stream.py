"""WebSocket relay tests against a fake Deepgram server running locally."""
import asyncio
import json
import threading

import pytest
import websockets

from app import config
from app.language import detect_languages


def _result(text, is_final, words):
    return json.dumps({
        "type": "Results",
        "is_final": is_final,
        "channel": {"alternatives": [{"transcript": text, "words": [{"word": w, "language": l} for w, l in words]}]},
    })


@pytest.fixture()
def fake_deepgram(monkeypatch):
    """Starts a fake upstream that echoes an interim + final result for each audio chunk."""
    received = {"auth": None, "query": None, "chunks": 0}
    ready = threading.Event()
    loop = asyncio.new_event_loop()

    async def handler(ws):
        received["auth"] = ws.request.headers.get("Authorization")
        received["query"] = ws.request.path
        async for msg in ws:
            if isinstance(msg, bytes):
                received["chunks"] += 1
                await ws.send(_result("कल meeting", False, [("कल", "hi"), ("meeting", "en")]))
                await ws.send(_result("कल meeting है", True, [("कल", "hi"), ("meeting", "en"), ("है", "hi")]))
            elif json.loads(msg).get("type") == "CloseStream":
                await ws.send(json.dumps({"type": "Metadata"}))
                await ws.close()
                return

    async def main():
        server = await websockets.serve(handler, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        monkeypatch.setattr(config, "DEEPGRAM_URL", f"ws://127.0.0.1:{port}/v1/listen")
        monkeypatch.setattr(config, "DEEPGRAM_API_KEY", "test-key")
        ready.set()
        await asyncio.Future()  # run until cancelled

    thread = threading.Thread(target=loop.run_forever, daemon=True)
    task = loop.create_task(main())
    thread.start()
    ready.wait(5)
    yield received
    loop.call_soon_threadsafe(task.cancel)
    loop.call_soon_threadsafe(loop.stop)


def test_ws_without_key_reports_error(client):
    with client.websocket_connect("/ws/transcribe") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error" and "DEEPGRAM_API_KEY" in msg["message"]


def test_ws_relays_interim_and_final_results(client, fake_deepgram):
    assert client.get("/api/config").json()["server_engine_available"] is True
    with client.websocket_connect("/ws/transcribe") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(b"\x1a\x45\xdf\xa3fake-webm-chunk")
        interim = ws.receive_json()
        final = ws.receive_json()
        ws.send_text(json.dumps({"type": "stop"}))
        closed = ws.receive_json()

    assert interim == {"type": "transcript", "text": "कल meeting", "is_final": False, "languages": ["hi", "en"]}
    assert final["is_final"] is True and final["text"] == "कल meeting है"
    assert closed == {"type": "closed"}
    assert fake_deepgram["auth"] == "Token test-key"
    assert "language=multi" in fake_deepgram["query"] and "model=nova-3" in fake_deepgram["query"]
    assert fake_deepgram["chunks"] == 1


def test_language_detection_unit():
    assert detect_languages("मेरा नाम Ravi है and I code") == ["en", "hi"]
    assert detect_languages("ನಮಸ್ಕಾರ hello") == ["en", "kn"]
    assert detect_languages("123 !!") == []
