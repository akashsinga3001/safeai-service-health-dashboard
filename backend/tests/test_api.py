import json

from fastapi.testclient import TestClient

from backend.app.main import create_app


def test_api_routes_and_filters(tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps([
        {"date": "2026-10-01", "service": "A", "region": "r", "requests": 100, "errors": 1, "p95_ms": 10, "cost_usd": 1},
        {"date": "2026-10-02", "service": "a", "region": "r", "requests": 200, "errors": 2, "p95_ms": None, "cost_usd": -1},
        {"date": "2026-10-03", "service": "b", "region": "r", "requests": 300, "errors": 3, "p95_ms": 30, "cost_usd": 3}
    ]), encoding="utf-8")
    client = TestClient(create_app(path, tmp_path / "no-dist"))

    response = client.get("/api/services")
    assert response.status_code == 200
    assert response.json() == {"services": ["a", "b"]}

    response = client.get("/api/usage", params={"service": "A", "from": "2026-10-02"})
    assert response.status_code == 200
    assert len(response.json()["records"]) == 1
    assert response.json()["records"][0]["p95_ms"] is None

    response = client.get("/api/summary", params={"from": "2026-10-02", "to": "2026-10-02"})
    assert response.status_code == 200
    assert response.json()["as_of"] == "2026-10-03"

    response = client.get("/api/data-notes")
    assert response.status_code == 200
    assert {n["field"] for n in response.json()["notes"]} >= {"p95_ms", "cost_usd", "record"}

    response = client.get("/api/usage", params={"from": "2026-10-03", "to": "2026-10-01"})
    assert response.status_code == 400


def test_api_reports_missing_data_file_as_server_error(tmp_path):
    client = TestClient(create_app(tmp_path / "missing.json", tmp_path / "none"))
    assert client.get("/api/services").status_code == 500
