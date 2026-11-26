from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
import re
from typing import Any

import pdfplumber
from pdfminer.pdfparser import PDFSyntaxError
from pdfminer.psparser import PSEOF


class PDFParseError(ValueError):
    pass


@dataclass(frozen=True)
class ParsedValue:
    source_site_code: str | None
    source_site_name: str | None
    source_context: dict[str, str | None]
    source_variable_name: str
    variable_code: str | None
    period_kind: str
    period_label: str | None
    observation_date: date | None
    value: Decimal | None
    raw_value: str | None
    value_status: str
    normalization_status: str
    raw_unit: str | None
    canonical_unit: str | None
    page_number: int
    row_number: int
    column_number: int


@dataclass(frozen=True)
class ParsedReport:
    report_date: date
    month_label: str | None
    values: tuple[ParsedValue, ...]
    site_rows: int
    ignored_total_rows: int


DAILY_FIELDS = (
    ("Min", "daily_air_temperature_minimum", "degC", 4),
    ("Max", "daily_air_temperature_maximum", "degC", 5),
    ("Lluvia", "daily_precipitation", "mm", 6),
)
MONTHLY_FIELDS = (
    ("Min.", "month_to_date_air_temperature_minimum", "degC", 7),
    ("Max.", "month_to_date_air_temperature_maximum", "degC", 8),
    ("Lluvia", "month_to_date_precipitation_accumulation", "mm", 9),
)


def _parse_report_date(text: str, filename: str) -> date:
    match = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text)
    if match is None:
        match = re.search(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d)", filename)
    if match is None:
        raise PDFParseError("No se pudo detectar la fecha del informe.")

    try:
        day, month, year = (int(part) for part in match.groups())
        return date(year, month, day)
    except ValueError as exc:
        raise PDFParseError("La fecha encontrada en el informe no es válida.") from exc


def _parse_decimal(raw_value: str | None, row_number: int, column_number: int) -> Decimal | None:
    if raw_value is None or not raw_value.strip():
        return None

    normalized = raw_value.strip().replace(",", ".")
    try:
        value = Decimal(normalized)
    except InvalidOperation as exc:
        raise PDFParseError(
            f"Valor numérico inválido en fila {row_number}, columna {column_number}: {raw_value!r}."
        ) from exc

    if not value.is_finite():
        raise PDFParseError(
            f"Valor no finito en fila {row_number}, columna {column_number}."
        )
    return value


def _normalize_cell(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _parse_table(
    table: list[list[Any]],
    report_date: date,
    month_label: str | None,
    page_number: int,
    initial_finca: str | None,
) -> tuple[list[ParsedValue], int, int, str | None]:
    header_index = next(
        (
            index
            for index, row in enumerate(table)
            if row and _normalize_cell(row[0]).casefold() == "finca"
        ),
        None,
    )
    if header_index is None:
        return [], 0, 0, initial_finca

    values: list[ParsedValue] = []
    site_rows = 0
    ignored_total_rows = 0
    current_finca = initial_finca

    for row_index, row in enumerate(table[header_index + 2 :], start=header_index + 2):
        cells = [_normalize_cell(value) for value in row]
        if len(cells) > 10:
            raise PDFParseError(
                f"La tabla de la página {page_number} tiene {len(cells)} columnas; se esperaban 10."
            )
        cells.extend([""] * (10 - len(cells)))

        finca, site_code, site_name, ue = cells[:4]
        if finca.casefold().startswith("total"):
            ignored_total_rows += 1
            continue
        if finca:
            current_finca = finca

        if not site_code and not any(cells[4:10]):
            continue
        site_rows += 1
        context = {
            "Finca": current_finca,
            "Casilla": site_code,
            "Sector": site_name or None,
            "UE": ue or None,
        }

        for period_kind, fields in (
            ("daily", DAILY_FIELDS),
            ("reported_month", MONTHLY_FIELDS),
        ):
            for field_name, variable_code, unit, column_index in fields:
                raw_value = cells[column_index] or None
                parsed_value = _parse_decimal(raw_value, row_index + 1, column_index + 1)
                is_daily = period_kind == "daily"
                is_mapped = is_daily or month_label is not None
                values.append(
                    ParsedValue(
                        source_site_code=site_code or None,
                        source_site_name=site_name or None,
                        source_context=context,
                        source_variable_name=field_name,
                        variable_code=variable_code if is_mapped else None,
                        period_kind=period_kind,
                        period_label=None if is_daily else month_label,
                        observation_date=report_date,
                        value=parsed_value,
                        raw_value=raw_value,
                        value_status="missing" if parsed_value is None else "measured",
                        normalization_status="normalized" if is_mapped else "pending_review",
                        raw_unit=unit,
                        canonical_unit=unit if is_mapped else None,
                        page_number=page_number,
                        row_number=row_index + 1,
                        column_number=column_index + 1,
                    )
                )

    return values, site_rows, ignored_total_rows, current_finca


def parse_ledesma_pdf(pdf_bytes: bytes, filename: str) -> ParsedReport:
    try:
        with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
            page_texts = [page.extract_text() or "" for page in pdf.pages]
            report_date = _parse_report_date("\n".join(page_texts[:2]), filename)
            month_match = re.search(
                r"Acum\.\s*Mes:\s*([A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+/\d{4})",
                "\n".join(page_texts),
                flags=re.IGNORECASE,
            )
            month_label = month_match.group(1) if month_match else None
            values: list[ParsedValue] = []
            total_site_rows = 0
            total_rows_ignored = 0
            current_finca: str | None = None

            for page_number, page in enumerate(pdf.pages, start=1):
                for table in page.extract_tables():
                    if not table:
                        continue
                    parsed, site_rows, ignored, current_finca = _parse_table(
                        table,
                        report_date,
                        month_label,
                        page_number,
                        current_finca,
                    )
                    values.extend(parsed)
                    total_site_rows += site_rows
                    total_rows_ignored += ignored
    except (PDFSyntaxError, PSEOF) as exc:
        raise PDFParseError("El archivo no se pudo leer como un PDF válido.") from exc

    if not values:
        raise PDFParseError("No se encontraron filas de estaciones meteorológicas en el PDF.")

    return ParsedReport(
        report_date=report_date,
        month_label=month_label,
        values=tuple(values),
        site_rows=total_site_rows,
        ignored_total_rows=total_rows_ignored,
    )
