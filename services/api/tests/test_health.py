from fastapi.testclient import TestClient

from app.config import settings
from app.database import get_engine
from app.main import app

client = TestClient(app)


def test_liveness_is_independent_of_database() -> None:
    response = client.get("/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_checks_database(monkeypatch) -> None:
    monkeypatch.setattr(settings, "database_url", "sqlite://")
    get_engine.cache_clear()

    response = client.get("/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}

    get_engine.cache_clear()

