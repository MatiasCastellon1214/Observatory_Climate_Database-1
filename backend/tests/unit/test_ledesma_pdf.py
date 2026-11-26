from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.ingestion.ledesma_pdf import PDFParseError, parse_ledesma_pdf
from app.ingestion.service import _identity_key


class FakePage:
    def __init__(self, table: list[list[str | None]]) -> None:
        self.table = table

    def extract_text(self) -> str:
        return "24/5/2026 Acum. Mes: May/2026"

    def extract_tables(self) -> list[list[list[str | None]]]:
        return [self.table]


class FakePDF:
    def __init__(self, page: FakePage) -> None:
        self.pages = [page]

    def __enter__(self) -> "FakePDF":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _table(second_minimum: str | None = None) -> list[list[str | None]]:
    return [
        ["Finca", "Casilla", "Sector", "UE", "24/5/2026", None, None, "Acum. Mes: May/2026", None, None],
        [None, None, None, None, "Min", "Max", "Lluvia", "Min.", "Max.", "Lluvia"],
        ["Paulina", "1101", "San Antonio", "5", "12,0", "18,0", "0,0", "11,2", "22,4", "8,0"],
        [None, "1102", "Prediliana", "11", second_minimum, None, "0,0", None, None, "7,5"],
        ["Total Paulina", None, None, None, "11,4", "19,0", "0,0", "10,1", "22,9", "6,0"],
    ]


def test_parser_extracts_and_normalizes_daily_and_monthly_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = FakePage(_table())
    monkeypatch.setattr(
        "app.ingestion.ledesma_pdf.pdfplumber.open",
        lambda _: FakePDF(page),
    )

    report = parse_ledesma_pdf(b"%PDF-test", "24.05.2026 TEMP.pdf")

    assert report.report_date == date(2026, 5, 24)
    assert report.month_label == "May/2026"
    assert report.site_rows == 2
    assert report.ignored_total_rows == 1
    assert len(report.values) == 12

    first_daily_minimum = report.values[0]
    assert first_daily_minimum.variable_code == "daily_air_temperature_minimum"
    assert first_daily_minimum.value == Decimal("12.0")
    assert first_daily_minimum.canonical_unit == "degC"
    assert first_daily_minimum.normalization_status == "normalized"

    second_daily_minimum = report.values[6]
    assert second_daily_minimum.value is None
    assert second_daily_minimum.value_status == "missing"

    second_daily_rainfall = report.values[8]
    assert second_daily_rainfall.value == Decimal("0.0")
    assert second_daily_rainfall.value_status == "measured"

    first_monthly_value = report.values[3]
    assert first_monthly_value.period_kind == "reported_month"
    assert first_monthly_value.period_label == "May/2026"
    assert first_monthly_value.observation_date == date(2026, 5, 24)
    assert first_monthly_value.variable_code == "month_to_date_air_temperature_minimum"
    assert first_monthly_value.raw_unit == "degC"
    assert first_monthly_value.canonical_unit == "degC"
    assert first_monthly_value.normalization_status == "normalized"
    assert _identity_key(
        "ledesma",
        report.report_date.isoformat(),
        first_monthly_value,
    ) == _identity_key(
        "ledesma",
        report.report_date.isoformat(),
        replace(first_monthly_value, variable_code=None, observation_date=None),
    )

    monthly_rainfall = report.values[5]
    assert monthly_rainfall.variable_code == "month_to_date_precipitation_accumulation"
    assert monthly_rainfall.canonical_unit == "mm"

    second_monthly_minimum = report.values[9]
    assert second_monthly_minimum.value is None
    assert second_monthly_minimum.raw_value is None
    assert second_monthly_minimum.value_status == "missing"
    assert second_monthly_minimum.canonical_unit == "degC"
    assert second_monthly_minimum.normalization_status == "normalized"


def test_parser_rejects_non_numeric_report_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = FakePage(_table(second_minimum="not-a-number"))
    monkeypatch.setattr(
        "app.ingestion.ledesma_pdf.pdfplumber.open",
        lambda _: FakePDF(page),
    )

    with pytest.raises(PDFParseError, match="Valor numérico inválido"):
        parse_ledesma_pdf(b"%PDF-test", "24.05.2026 TEMP.pdf")


def test_parser_does_not_normalize_month_values_without_month_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = FakePage(_table())
    monkeypatch.setattr(page, "extract_text", lambda: "24/5/2026")
    monkeypatch.setattr(
        "app.ingestion.ledesma_pdf.pdfplumber.open",
        lambda _: FakePDF(page),
    )

    report = parse_ledesma_pdf(b"%PDF-test", "24.05.2026 TEMP.pdf")

    monthly_minimum = report.values[3]
    assert monthly_minimum.period_kind == "reported_month"
    assert monthly_minimum.observation_date == date(2026, 5, 24)
    assert monthly_minimum.period_label is None
    assert monthly_minimum.raw_unit == "degC"
    assert monthly_minimum.canonical_unit is None
    assert monthly_minimum.variable_code is None
    assert monthly_minimum.normalization_status == "pending_review"
