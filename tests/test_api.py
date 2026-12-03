HINGLISH = "कल meeting है at 10 AM, please slides ready रखना"


def create(client, **kw):
    payload = {"text": HINGLISH, "engine": "browser", "duration_seconds": 4.2, **kw}
    r = client.post("/api/transcriptions", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_detects_languages_and_title(client):
    t = create(client)
    assert t["id"] > 0
    assert set(t["languages"]) == {"hi", "en"}
    assert t["word_count"] == 10
    assert t["title"].startswith("कल meeting है")
    assert t["engine"] == "browser"
    assert t["created_at"].endswith(("Z", "+00:00"))


def test_create_uses_engine_language_tags(client):
    t = create(client, languages=["hi-IN", "en", "en"])
    assert t["languages"] == ["hi", "en"]


def test_create_rejects_blank_and_bad_engine(client):
    assert client.post("/api/transcriptions", json={"text": "   "}).status_code == 422
    assert client.post("/api/transcriptions", json={"text": "hi", "engine": "x"}).status_code == 422


def test_read_one_and_404(client):
    t = create(client, title="Standup")
    r = client.get(f"/api/transcriptions/{t['id']}")
    assert r.status_code == 200 and r.json()["title"] == "Standup"
    assert client.get("/api/transcriptions/9999").status_code == 404


def test_list_search_filter_paginate(client):
    create(client, title="Hinglish note")
    client.post("/api/transcriptions", json={"text": "Only English words here", "title": "English note"})
    client.post("/api/transcriptions", json={"text": "नमस्ते आप कैसे हैं", "title": "Hindi note"})

    r = client.get("/api/transcriptions").json()
    assert r["total"] == 3 and r["items"][0]["title"] == "Hindi note"  # newest first

    assert client.get("/api/transcriptions", params={"q": "english"}).json()["total"] == 1
    assert client.get("/api/transcriptions", params={"q": "नमस्ते"}).json()["total"] == 1
    assert client.get("/api/transcriptions", params={"language": "hi"}).json()["total"] == 2
    assert client.get("/api/transcriptions", params={"language": "en"}).json()["total"] == 2
    assert client.get("/api/transcriptions", params={"engine": "manual"}).json()["total"] == 2

    page2 = client.get("/api/transcriptions", params={"page": 2, "page_size": 2}).json()
    assert len(page2["items"]) == 1 and page2["total"] == 3
    oldest = client.get("/api/transcriptions", params={"sort": "oldest"}).json()
    assert oldest["items"][0]["title"] == "Hinglish note"


def test_update_partial_and_relabels_languages(client):
    t = create(client)
    r = client.put(f"/api/transcriptions/{t['id']}", json={"title": "Renamed"})
    assert r.status_code == 200 and r.json()["text"] == HINGLISH and r.json()["title"] == "Renamed"

    r = client.put(f"/api/transcriptions/{t['id']}", json={"text": "Now fully English"})
    body = r.json()
    assert body["languages"] == ["en"] and body["word_count"] == 3 and body["title"] == "Renamed"
    assert client.put("/api/transcriptions/9999", json={"title": "x"}).status_code == 404
    assert client.put(f"/api/transcriptions/{t['id']}", json={"text": " "}).status_code == 422


def test_delete(client):
    t = create(client)
    assert client.delete(f"/api/transcriptions/{t['id']}").status_code == 204
    assert client.get(f"/api/transcriptions/{t['id']}").status_code == 404
    assert client.delete(f"/api/transcriptions/{t['id']}").status_code == 404


def test_stats(client):
    create(client)
    client.post("/api/transcriptions", json={"text": "hello world"})
    s = client.get("/api/transcriptions/stats").json()
    assert s["total"] == 2
    assert s["total_words"] == 12
    assert s["total_duration_seconds"] == 4.2
    assert s["by_language"] == {"en": 2, "hi": 1}
    assert s["by_engine"] == {"browser": 1, "manual": 1}


def test_pages_served(client):
    assert "Live transcription" in client.get("/").text
    assert "Transcription history" in client.get("/dashboard").text
    assert client.get("/static/live.js").status_code == 200
    assert client.get("/api/config").json()["server_engine_available"] is False
