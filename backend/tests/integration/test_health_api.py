import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import get_db
from app.main import app


def test_application_imports_and_serves_health_and_swagger(
    client: TestClient,
) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200


def test_database_health_endpoint_returns_postgis_version(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Result:
        def scalar_one(self) -> str:
            return "POSTGIS=3.5"

    class FakeSession:
        def execute(self, statement: object) -> Result:
            return Result()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_db,
        lambda: FakeSession(),
    )

    response = client.get("/health/db")

    assert response.status_code == 200
    assert response.json()["postgis_version"] == "POSTGIS=3.5"


def test_database_health_endpoint_hides_connection_errors(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BrokenSession:
        def execute(self, statement: object) -> None:
            raise SQLAlchemyError("secret connection details")

    monkeypatch.setitem(
        app.dependency_overrides,
        get_db,
        lambda: BrokenSession(),
    )

    response = client.get("/health/db")

    assert response.status_code == 503
    assert "secret connection details" not in response.text
