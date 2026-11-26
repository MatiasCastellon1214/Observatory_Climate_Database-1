from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.observations import (
    DataSource,
    IngestionBatch,
    Observation,
    SourceDocument,
    Variable,
    VariableAlias,
)


def get_or_create_data_source(session: Session, code: str, name: str) -> DataSource:
    statement = insert(DataSource).values(code=code, name=name)
    session.execute(statement.on_conflict_do_nothing(index_elements=[DataSource.code]))
    source = session.scalar(select(DataSource).where(DataSource.code == code))
    if source is None:
        raise RuntimeError(f"No se pudo obtener la fuente de datos {code!r}.")
    return source


def find_document_by_hash(
    session: Session,
    data_source_id: UUID,
    sha256_digest: str,
) -> SourceDocument | None:
    return session.scalar(
        select(SourceDocument).where(
            SourceDocument.data_source_id == data_source_id,
            SourceDocument.sha256 == sha256_digest,
        )
    )


def create_source_document(
    session: Session,
    *,
    document_id: UUID,
    data_source_id: UUID,
    original_filename: str,
    storage_key: str,
    media_type: str,
    file_size_bytes: int,
    sha256_digest: str,
    report_date: date | None,
    document_status: str,
) -> SourceDocument:
    document = SourceDocument(
        id=document_id,
        data_source_id=data_source_id,
        original_filename=original_filename,
        storage_key=storage_key,
        media_type=media_type,
        file_size_bytes=file_size_bytes,
        sha256=sha256_digest,
        report_date=report_date,
        document_status=document_status,
    )
    session.add(document)
    session.flush()
    return document


def create_ingestion_batch(
    session: Session,
    *,
    batch_id: UUID,
    data_source_id: UUID,
    document_id: UUID,
    mechanism: str,
    status: str,
    error_summary: str | None,
) -> IngestionBatch:
    batch = IngestionBatch(
        id=batch_id,
        data_source_id=data_source_id,
        document_id=document_id,
        mechanism=mechanism,
        status=status,
        error_summary=error_summary,
    )
    session.add(batch)
    session.flush()
    return batch


def _get_or_create_variable(
    session: Session,
    code: str,
    definition: tuple[str, str, str],
) -> Variable:
    name, dimension, unit = definition
    statement = insert(Variable).values(
        code=code,
        name=name,
        physical_dimension=dimension,
        canonical_unit=unit,
    )
    session.execute(statement.on_conflict_do_nothing(index_elements=[Variable.code]))
    variable = session.scalar(select(Variable).where(Variable.code == code))
    if variable is None:
        raise RuntimeError(f"No se pudo obtener la variable {code!r}.")
    return variable


def get_or_create_variable_alias(
    session: Session,
    *,
    data_source_id: UUID,
    source_name: str,
    period_kind: str,
    variable_code: str | None,
    variable_definitions: dict[str, tuple[str, str, str]],
) -> VariableAlias:
    alias = session.scalar(
        select(VariableAlias).where(
            VariableAlias.data_source_id == data_source_id,
            VariableAlias.source_name == source_name,
            VariableAlias.period_kind == period_kind,
        )
    )
    if alias is None:
        variable_id = None
        if variable_code is not None:
            variable_id = _get_or_create_variable(
                session,
                variable_code,
                variable_definitions[variable_code],
            ).id
        alias = VariableAlias(
            data_source_id=data_source_id,
            source_name=source_name,
            period_kind=period_kind,
            variable_id=variable_id,
            status="approved" if variable_id is not None else "pending_review",
        )
        session.add(alias)
        session.flush()
    elif variable_code is not None:
        variable = _get_or_create_variable(
            session,
            variable_code,
            variable_definitions[variable_code],
        )
        if alias.variable_id != variable.id or alias.status != "approved":
            alias.variable_id = variable.id
            alias.status = "approved"
            session.flush()
    return alias


def create_observation_version(
    session: Session,
    identity_key: str,
    values: dict[str, Any],
) -> Observation:
    previous = session.scalar(
        select(Observation)
        .where(
            Observation.identity_key == identity_key,
            Observation.is_current.is_(True),
        )
        .with_for_update()
    )
    if previous is None:
        version_number = 1
        previous_version_id = None
    else:
        previous.is_current = False
        session.flush()
        version_number = previous.version_number + 1
        previous_version_id = previous.id

    observation = Observation(
        identity_key=identity_key,
        version_number=version_number,
        previous_version_id=previous_version_id,
        is_current=True,
        **values,
    )
    session.add(observation)
    return observation
