from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.ingestion.ledesma_pdf import PDFParseError, ParsedReport, ParsedValue, parse_ledesma_pdf
from app.repositories.ingestion import (
    create_ingestion_batch,
    create_observation_version,
    create_source_document,
    find_document_by_hash,
    get_or_create_data_source,
    get_or_create_variable_alias,
)

SOURCE_CODE = "ledesma"
SOURCE_NAME = "Ledesma"
PROCESS_VERSION = "ledesma-pdf-v1"

VARIABLES = {
    "daily_air_temperature_minimum": (
        "Temperatura mínima diaria",
        "temperature",
        "degC",
    ),
    "daily_air_temperature_maximum": (
        "Temperatura máxima diaria",
        "temperature",
        "degC",
    ),
    "daily_precipitation": ("Precipitación diaria", "precipitation", "mm"),
    "month_to_date_air_temperature_minimum": (
        "Temperatura mínima del mes hasta la fecha del informe",
        "temperature",
        "degC",
    ),
    "month_to_date_air_temperature_maximum": (
        "Temperatura máxima del mes hasta la fecha del informe",
        "temperature",
        "degC",
    ),
    "month_to_date_precipitation_accumulation": (
        "Precipitación acumulada del mes hasta la fecha del informe",
        "precipitation",
        "mm",
    ),
}


@dataclass(frozen=True)
class IngestionResult:
    document_id: str
    status: str
    report_date: str | None
    source_rows: int
    daily_values: int
    monthly_values: int
    missing_values: int
    ignored_total_rows: int
    duplicate: bool = False
    error: str | None = None


def _identity_key(source_code: str, report_date: str, parsed: ParsedValue) -> str:
    identity_variable = (
        parsed.variable_code
        if parsed.period_kind == "daily"
        else parsed.source_variable_name
    )
    identity = json.dumps(
        [
            source_code,
            parsed.source_site_code,
            parsed.source_context,
            identity_variable,
            parsed.period_kind,
            parsed.observation_date.isoformat() if parsed.observation_date else report_date,
            parsed.period_label,
        ],
        ensure_ascii=False,
        sort_keys=True,
    )
    return sha256(identity.encode("utf-8")).hexdigest()


def _insert_observation(
    session: Session,
    source_id: UUID,
    document_id: UUID,
    batch_id: UUID,
    report: ParsedReport,
    parsed: ParsedValue,
) -> None:
    alias = get_or_create_variable_alias(
        session,
        data_source_id=source_id,
        source_name=parsed.source_variable_name,
        period_kind=parsed.period_kind,
        variable_code=parsed.variable_code,
        variable_definitions=VARIABLES,
    )
    identity_key = _identity_key(SOURCE_CODE, report.report_date.isoformat(), parsed)
    create_observation_version(
        session,
        identity_key=identity_key,
        values={
            "data_source_id": source_id,
            "document_id": document_id,
            "ingestion_batch_id": batch_id,
            "variable_id": alias.variable_id,
            "variable_alias_id": alias.id,
            "source_site_code": parsed.source_site_code,
            "source_site_name": parsed.source_site_name,
            "source_context": parsed.source_context,
            "source_variable_name": parsed.source_variable_name,
            "period_kind": parsed.period_kind,
            "period_label": parsed.period_label,
            "observation_date": parsed.observation_date,
            "value": parsed.value,
            "raw_value": parsed.raw_value,
            "value_status": parsed.value_status,
            "normalization_status": parsed.normalization_status,
            "raw_unit": parsed.raw_unit,
            "canonical_unit": parsed.canonical_unit,
            "source_location": {
                "page": parsed.page_number,
                "row": parsed.row_number,
                "column": parsed.column_number,
            },
        },
    )


def ingest_ledesma_pdf(
    session: Session,
    filename: str,
    pdf_bytes: bytes,
    storage_root: Path,
) -> IngestionResult:
    source = get_or_create_data_source(session, SOURCE_CODE, SOURCE_NAME)
    file_digest = sha256(pdf_bytes).hexdigest()
    existing_document = find_document_by_hash(
        session,
        source.id,
        file_digest,
    )
    if existing_document is not None:
        return IngestionResult(
            document_id=str(existing_document.id),
            status=(
                "already_processed"
                if existing_document.document_status == "processed"
                else "already_received"
            ),
            report_date=(
                existing_document.report_date.isoformat()
                if existing_document.report_date
                else None
            ),
            source_rows=0,
            daily_values=0,
            monthly_values=0,
            missing_values=0,
            ignored_total_rows=0,
            duplicate=True,
        )

    document_id = uuid4()
    batch_id = uuid4()
    parse_error: PDFParseError | None = None
    report: ParsedReport | None = None
    try:
        report = parse_ledesma_pdf(pdf_bytes, filename)
    except PDFParseError as exc:
        parse_error = exc

    storage_status = "rejected" if parse_error else "processed"
    storage_key = f"{storage_status}/{document_id}.pdf"
    file_path = storage_root / storage_key
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(pdf_bytes)

    try:
        create_source_document(
            session,
            document_id=document_id,
            data_source_id=source.id,
            original_filename=Path(filename).name,
            storage_key=storage_key,
            media_type="application/pdf",
            file_size_bytes=len(pdf_bytes),
            sha256_digest=file_digest,
            report_date=report.report_date if report else None,
            document_status=storage_status,
        )
        batch = create_ingestion_batch(
            session,
            batch_id=batch_id,
            data_source_id=source.id,
            document_id=document_id,
            mechanism="pdf",
            status="failed" if parse_error else "processing",
            error_summary=str(parse_error) if parse_error else None,
        )

        if parse_error is not None:
            batch.finished_at = datetime.now(timezone.utc)
            session.commit()
        else:
            if report is None:
                raise RuntimeError(
                    "La ingestión no produjo un resultado ni un error de análisis."
                )
            for parsed in report.values:
                _insert_observation(
                    session,
                    source.id,
                    document_id,
                    batch_id,
                    report,
                    parsed,
                )
            batch.status = "completed"
            batch.finished_at = datetime.now(timezone.utc)
            session.commit()
    except IntegrityError:
        session.rollback()
        file_path.unlink(missing_ok=True)
        existing_document = find_document_by_hash(session, source.id, file_digest)
        if existing_document is None:
            raise
        return IngestionResult(
            document_id=str(existing_document.id),
            status=(
                "already_processed"
                if existing_document.document_status == "processed"
                else "already_received"
            ),
            report_date=(
                existing_document.report_date.isoformat()
                if existing_document.report_date
                else None
            ),
            source_rows=0,
            daily_values=0,
            monthly_values=0,
            missing_values=0,
            ignored_total_rows=0,
            duplicate=True,
        )
    except SQLAlchemyError:
        session.rollback()
        file_path.unlink(missing_ok=True)
        raise

    if parse_error is not None:
        return IngestionResult(
            document_id=str(document_id),
            status="rejected",
            report_date=None,
            source_rows=0,
            daily_values=0,
            monthly_values=0,
            missing_values=0,
            ignored_total_rows=0,
            error=str(parse_error),
        )

    if report is None:
        raise RuntimeError("La ingestión no produjo un resultado ni un error de análisis.")

    return IngestionResult(
        document_id=str(document_id),
        status="processed",
        report_date=report.report_date.isoformat(),
        source_rows=report.site_rows,
        daily_values=sum(value.period_kind == "daily" for value in report.values),
        monthly_values=sum(
            value.period_kind == "reported_month" for value in report.values
        ),
        missing_values=sum(value.value_status == "missing" for value in report.values),
        ignored_total_rows=report.ignored_total_rows,
    )
