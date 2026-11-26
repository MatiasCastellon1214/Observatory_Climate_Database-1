import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.health import database_health


class FakeResult:
    def __init__(self, value: str) -> None:
        self.value = value

    def scalar_one(self) -> str:
        return self.value


class FakeSession:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def execute(self, statement: object) -> FakeResult:
        query = str(statement)
        self.statements.append(query)
        if query == "SELECT 1":
            return FakeResult("1")
        return FakeResult("POSTGIS=3.5")


def test_database_health_checks_sql_and_postgis() -> None:
    session = FakeSession()

    result = database_health(session=session)  # type: ignore[arg-type]

    assert result == {
        "status": "ok",
        "database": "connected",
        "postgis_version": "POSTGIS=3.5",
    }
    assert session.statements == [
        "SELECT 1",
        "SELECT PostGIS_Full_Version()",
    ]


def test_database_health_propagates_database_errors() -> None:
    class BrokenSession:
        def execute(self, statement: object) -> None:
            raise SQLAlchemyError("connection detail must not be exposed")

    with pytest.raises(HTTPException) as exc_info:
        database_health(session=BrokenSession())  # type: ignore[arg-type]

    assert exc_info.value.status_code == 503
    assert "connection detail" not in str(exc_info.value)

