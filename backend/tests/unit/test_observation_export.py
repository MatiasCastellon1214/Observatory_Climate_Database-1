import csv
from datetime import date
from io import BytesIO, StringIO
import json
from unittest.mock import Mock
from uuid import uuid4

from openpyxl import load_workbook
import pytest

from app.repositories.observations import list_public_observations
from app.schemas.observations import ObservationResponse
from app.services import observations as observation_service
from app.services.observations import (
    InvalidObservationFilters,
    ObservationFilters,
    _safe_text,
)


def _observation() -> ObservationResponse:
    return ObservationResponse(
        id=uuid4(),
        source_code="ledesma",
        source_name="Ledesma",
        source_site_code="1101",
        source_site_name="Finca A",
        source_context={"Finca": "Finca A", "Sector": "Norte", "UE": "1"},
        period_kind="daily",
        period_label=None,
        variable_code="daily_air_temperature_minimum",
        variable_name="Temperatura mínima diaria",
        observation_date=date(2026, 5, 24),
        value=-0.25,
        value_status="observed",
        unit="degC",
        source_document="24.05.2026 TEMP.pdf",
    )


def test_query_orders_observations_newest_first() -> None:
    session = Mock()
    session.execute.return_value.all.return_value = []

    list_public_observations(session)
    statement = session.execute.call_args.args[0]
    sql = str(statement)
    assert "observations.observation_date DESC" in sql


def test_query_can_select_monthly_aggregates() -> None:
    session = Mock()
    session.execute.return_value.all.return_value = []

    list_public_observations(session, period_kind="reported_month")
    statement = session.execute.call_args.args[0]
    compiled = statement.compile()

    assert "observations.period_kind =" in str(statement)
    assert "reported_month" in compiled.params.values()


def test_exact_date_cannot_be_combined_with_date_range() -> None:
    filters = ObservationFilters(
        observation_date=date(2026, 5, 24),
        start_date=date(2026, 5, 1),
    )
    with pytest.raises(InvalidObservationFilters, match="Use date"):
        observation_service._validate_filters(filters)


def test_csv_export_is_downloadable_and_preserves_numeric_values(monkeypatch) -> None:
    observation = _observation().model_copy(
        update={"source_site_name": "=HYPERLINK(\"https://example.test\")"}
    )
    monkeypatch.setattr(
        observation_service,
        "_all_filtered_observations",
        Mock(return_value=[observation]),
    )

    content = observation_service.export_observations_csv(
        object(), ObservationFilters()
    )
    assert content.startswith("\ufeff")
    rows = list(csv.reader(StringIO(content.lstrip("\ufeff"))))
    assert rows[0][0] == "id"
    assert rows[1][4].startswith("'=")
    assert rows[1][12] == "-0.25"


def test_json_export_is_valid_and_keeps_response_fields(monkeypatch) -> None:
    observation = _observation().model_copy(
        update={
            "period_kind": "reported_month",
            "period_label": "Feb/2026",
            "observation_date": date(2026, 2, 1),
            "source_document": "01.2.2026 TEMP.pdf",
        }
    )
    monkeypatch.setattr(
        observation_service,
        "_all_filtered_observations",
        Mock(return_value=[observation]),
    )

    content = observation_service.export_observations_json(
        object(), ObservationFilters()
    )

    data = json.loads(content)
    assert data[0]["observation_date"] == "2026-02-01"
    assert data[0]["source_context"]["Sector"] == "Norte"
    assert data[0]["period_kind"] == "reported_month"
    assert data[0]["period_label"] == "Feb/2026"


def test_xlsx_export_escapes_formula_like_text(monkeypatch) -> None:
    observation = _observation().model_copy(
        update={"source_site_name": "=HYPERLINK(\"https://example.test\")"}
    )
    monkeypatch.setattr(
        observation_service,
        "_all_filtered_observations",
        Mock(return_value=[observation]),
    )

    content = observation_service.export_observations_xlsx(
        object(), ObservationFilters()
    )
    sheet = load_workbook(BytesIO(content), data_only=False).active
    assert sheet["E2"].value == "'=HYPERLINK(\"https://example.test\")"
    assert sheet["M2"].value == -0.25
    assert sheet["I2"].value.date() == date(2026, 5, 24)


def test_safe_text_escapes_formula_indicators_after_whitespace() -> None:
    assert _safe_text(" \t=1+1").startswith("'")
    assert _safe_text("-0.25") == "'-0.25"
