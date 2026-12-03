import csv
import io


def seed(client):
    client.post("/api/transcriptions", json={"text": "कल meeting है at 10 AM", "title": "Standup", "engine": "browser"})
    client.post("/api/transcriptions", json={"text": "Only English here", "title": "=SUM(A1:A2)"})


def test_export_csv_all(client):
    seed(client)
    r = client.get("/api/transcriptions/export")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"] and ".csv" in r.headers["content-disposition"]
    assert r.text.startswith("﻿")
    rows = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    assert len(rows) == 2
    standup = next(row for row in rows if row["title"] == "Standup")
    assert standup["text"] == "कल meeting है at 10 AM"
    assert set(standup["languages"].split(",")) == {"hi", "en"}


def test_export_csv_neutralises_formulas(client):
    seed(client)
    rows = list(csv.DictReader(io.StringIO(client.get("/api/transcriptions/export").text.lstrip("﻿"))))
    assert any(row["title"] == "'=SUM(A1:A2)" for row in rows)


def test_export_respects_filters(client):
    seed(client)
    r = client.get("/api/transcriptions/export", params={"format": "json", "language": "hi"})
    assert r.headers["content-type"].startswith("application/json")
    data = r.json()
    assert [d["title"] for d in data] == ["Standup"]
    assert set(data[0]["languages"]) == {"hi", "en"}


def test_export_empty_and_bad_format(client):
    r = client.get("/api/transcriptions/export")
    assert r.status_code == 200 and r.text.lstrip("﻿").strip().startswith("id,title")
    assert client.get("/api/transcriptions/export", params={"format": "xml"}).status_code == 422
