def make(client, n):
    return [client.post("/api/transcriptions", json={"text": f"note number {i}"}).json()["id"] for i in range(n)]


def test_bulk_delete_removes_only_given_ids(client):
    ids = make(client, 4)
    r = client.post("/api/transcriptions/bulk-delete", json={"ids": ids[:3]})
    assert r.status_code == 200
    assert r.json() == {"deleted": 3, "not_found": []}
    remaining = client.get("/api/transcriptions").json()
    assert remaining["total"] == 1 and remaining["items"][0]["id"] == ids[3]


def test_bulk_delete_reports_unknown_and_duplicates(client):
    ids = make(client, 1)
    r = client.post("/api/transcriptions/bulk-delete", json={"ids": [ids[0], ids[0], 999]})
    assert r.json() == {"deleted": 1, "not_found": [999]}


def test_bulk_delete_validation(client):
    assert client.post("/api/transcriptions/bulk-delete", json={"ids": []}).status_code == 422
    assert client.post("/api/transcriptions/bulk-delete", json={"ids": list(range(1, 102))}).status_code == 422
    assert client.post("/api/transcriptions/bulk-delete", json={}).status_code == 422
