import csv
from dataclasses import dataclass
from datetime import date
from io import BytesIO, StringIO
import json
from typing import Literal

from openpyxl import Workbook
from sqlalchemy.orm import Session

from app.repositories.observations import (
    ObservationQueryFilters,
    ObservationRow,
    count_public_observations,
    list_public_observations,
)
from app.schemas.observations import ObservationResponse


@dataclass(frozen=True)
class ObservationFilters:
    source_code: str | None = None
    site_code: str | None = None
    variable_code: str | None = None
    period_kind: Literal["daily", "reported_month"] | None = "daily"
    observation_date: date | None = None
    start_date: date | None = None
    end_date: date | None = None


class InvalidObservationFilters(ValueError):
    pass


def _validate_filters(filters: ObservationFilters) -> None:
    if filters.observation_date and (filters.start_date or filters.end_date):
        raise InvalidObservationFilters(
            "Use date o el rango start_date/end_date, pero no ambos."
        )
    if filters.start_date and filters.end_date and filters.start_date > filters.end_date:
        raise InvalidObservationFilters("start_date no puede ser posterior a end_date.")


def _repository_filters(filters: ObservationFilters) -> ObservationQueryFilters:
    return {
        "source_code": filters.source_code,
        "site_code": filters.site_code,
        "variable_code": filters.variable_code,
        "period_kind": filters.period_kind,
        "observation_date": filters.observation_date,
        "start_date": filters.start_date,
        "end_date": filters.end_date,
    }


def _to_response(row: ObservationRow) -> ObservationResponse:
    observation, source, variable, document = row
    if observation.observation_date is None:
        raise RuntimeError("La consulta pública devolvió una observación sin fecha.")
    return ObservationResponse(
        id=observation.id,
        source_code=source.code,
        source_name=source.name,
        source_site_code=observation.source_site_code,
        source_site_name=observation.source_site_name,
        source_context=observation.source_context,
        period_kind=observation.period_kind,
        period_label=observation.period_label,
        variable_code=variable.code,
        variable_name=variable.name,
        observation_date=observation.observation_date,
        value=float(observation.value) if observation.value is not None else None,
        value_status=observation.value_status,
        unit=variable.canonical_unit,
        source_document=document.original_filename,
    )


def list_observations(
    session: Session,
    filters: ObservationFilters,
    *,
    limit: int,
    offset: int,
) -> tuple[list[ObservationResponse], int]:
    _validate_filters(filters)
    query_filters = _repository_filters(filters)
    rows = list_public_observations(
        session,
        **query_filters,
        limit=limit,
        offset=offset,
    )
    total = count_public_observations(session, **query_filters)
    return [_to_response(row) for row in rows], total


def _all_filtered_observations(
    session: Session,
    filters: ObservationFilters,
) -> list[ObservationResponse]:
    _validate_filters(filters)
    rows = list_public_observations(
        session,
        **_repository_filters(filters),
    )
    return [_to_response(row) for row in rows]


def _safe_text(value: str | None) -> str:
    if value is None:
        return ""
    if value.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _export_headers() -> list[str]:
    return [
        "id",
        "source",
        "source_name",
        "site_code",
        "site_name",
        "finca",
        "sector",
        "ue",
        "date",
        "period_kind",
        "period_label",
        "variable",
        "value",
        "unit",
        "value_status",
        "source_document",
    ]


def _export_row(item: ObservationResponse) -> list[str | date | float | None]:
    return [
        str(item.id),
        _safe_text(item.source_code),
        _safe_text(item.source_name),
        _safe_text(item.source_site_code),
        _safe_text(item.source_site_name),
        _safe_text(item.source_context.get("Finca")),
        _safe_text(item.source_context.get("Sector")),
        _safe_text(item.source_context.get("UE")),
        item.observation_date,
        _safe_text(item.period_kind),
        _safe_text(item.period_label),
        _safe_text(item.variable_code),
        item.value,
        _safe_text(item.unit),
        _safe_text(item.value_status),
        _safe_text(item.source_document),
    ]


def export_observations_json(
    session: Session,
    filters: ObservationFilters,
) -> str:
    items = _all_filtered_observations(session, filters)
    return json.dumps(
        [item.model_dump(mode="json") for item in items],
        ensure_ascii=False,
        indent=2,
    )


def export_observations_csv(
    session: Session,
    filters: ObservationFilters,
) -> str:
    items = _all_filtered_observations(session, filters)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(_export_headers())
    for item in items:
        writer.writerow(_export_row(item))
    return "\ufeff" + output.getvalue()


def export_observations_xlsx(
    session: Session,
    filters: ObservationFilters,
) -> bytes:
    items = _all_filtered_observations(session, filters)
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Observaciones"
    worksheet.append(_export_headers())
    for item in items:
        worksheet.append(_export_row(item))

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions
    for column, width in {
        "A": 38,
        "B": 16,
        "C": 24,
        "D": 16,
        "E": 28,
        "F": 22,
        "G": 24,
        "H": 12,
        "I": 14,
        "J": 16,
        "K": 16,
        "L": 36,
        "M": 14,
        "N": 12,
        "O": 16,
        "P": 30,
    }.items():
        worksheet.column_dimensions[column].width = width

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
