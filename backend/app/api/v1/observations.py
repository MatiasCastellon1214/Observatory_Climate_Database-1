from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.observations import ObservationResponse
from app.services.observations import (
    InvalidObservationFilters,
    ObservationFilters,
    export_observations_csv,
    export_observations_json,
    export_observations_xlsx,
    list_observations as query_observations,
)

router = APIRouter()
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _filters(
    source: str | None,
    site_code: str | None,
    variable: str | None,
    period_kind: Literal["daily", "reported_month"],
    observation_date: date | None,
    start_date: date | None,
    end_date: date | None,
) -> ObservationFilters:
    return ObservationFilters(
        source_code=source,
        site_code=site_code,
        variable_code=variable,
        period_kind=period_kind,
        observation_date=observation_date,
        start_date=start_date,
        end_date=end_date,
    )


def _validate_filter_error(error: InvalidObservationFilters) -> HTTPException:
    return HTTPException(status_code=422, detail=str(error))


@router.get("/export.csv")
def download_observations_csv(
    source: str | None = None,
    site_code: str | None = None,
    variable: str | None = None,
    period_kind: Literal["daily", "reported_month"] = "daily",
    date: date | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    session: Session = Depends(get_db),
) -> Response:
    try:
        content = export_observations_csv(
            session,
            _filters(
                source,
                site_code,
                variable,
                period_kind,
                date,
                start_date,
                end_date,
            ),
        )
    except InvalidObservationFilters as error:
        raise _validate_filter_error(error) from error
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="observations.csv"'},
    )


@router.get("/export.json")
def download_observations_json(
    source: str | None = None,
    site_code: str | None = None,
    variable: str | None = None,
    period_kind: Literal["daily", "reported_month"] = "daily",
    date: date | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    session: Session = Depends(get_db),
) -> Response:
    try:
        content = export_observations_json(
            session,
            _filters(
                source,
                site_code,
                variable,
                period_kind,
                date,
                start_date,
                end_date,
            ),
        )
    except InvalidObservationFilters as error:
        raise _validate_filter_error(error) from error
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="observations.json"'},
    )


@router.get("/export.xlsx")
def download_observations_xlsx(
    source: str | None = None,
    site_code: str | None = None,
    variable: str | None = None,
    period_kind: Literal["daily", "reported_month"] = "daily",
    date: date | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    session: Session = Depends(get_db),
) -> Response:
    try:
        content = export_observations_xlsx(
            session,
            _filters(
                source,
                site_code,
                variable,
                period_kind,
                date,
                start_date,
                end_date,
            ),
        )
    except InvalidObservationFilters as error:
        raise _validate_filter_error(error) from error
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="observations.xlsx"'},
    )


@router.get("", response_model=list[ObservationResponse])
def list_observations(
    response: Response,
    source: str | None = None,
    site_code: str | None = None,
    variable: str | None = None,
    period_kind: Literal["daily", "reported_month"] = "daily",
    date: date | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: Annotated[int, Query(ge=1, le=10000)] = 1000,
    offset: Annotated[int, Query(ge=0)] = 0,
    session: Session = Depends(get_db),
) -> list[ObservationResponse]:
    try:
        items, total = query_observations(
            session,
            _filters(
                source,
                site_code,
                variable,
                period_kind,
                date,
                start_date,
                end_date,
            ),
            limit=limit,
            offset=offset,
        )
    except InvalidObservationFilters as error:
        raise _validate_filter_error(error) from error
    response.headers["X-Total-Count"] = str(total)
    return items
