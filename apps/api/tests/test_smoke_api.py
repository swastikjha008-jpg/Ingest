def test_health_and_capabilities(client):
    assert client.get("/api/v1/health").json() == {"status": "ok"}
    r = client.get("/api/v1/capabilities").json()
    assert r["engines"]["lite"]["available"] and not r["features"]["ocr"]
    assert client.get("/api/v1/ready").status_code == 200


def test_requires_auth(client):
    r = client.get("/api/v1/documents")
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHENTICATED"
