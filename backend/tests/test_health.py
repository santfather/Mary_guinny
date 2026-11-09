from fastapi.testclient import TestClient

from app.main import create_app


def test_health_reports_database_ok(test_settings) -> None:
    app = create_app(test_settings())
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_api_health_alias(test_settings) -> None:
    app = create_app(test_settings())
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
