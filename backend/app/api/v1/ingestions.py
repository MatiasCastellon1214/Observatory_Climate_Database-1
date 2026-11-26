from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.ingestion.service import IngestionResult, ingest_ledesma_pdf
from app.schemas.ingestions import IngestionResponse

router = APIRouter()
MAX_PDF_SIZE_BYTES = 20 * 1024 * 1024


def _response(result: IngestionResult) -> IngestionResponse:
    return IngestionResponse(
        document_id=result.document_id,
        status=result.status,
        report_date=result.report_date,
        source_rows=result.source_rows,
        daily_values=result.daily_values,
        monthly_values=result.monthly_values,
        missing_values=result.missing_values,
        ignored_total_rows=result.ignored_total_rows,
        duplicate=result.duplicate,
    )


@router.post(
    "/ledesma-pdf",
    response_model=IngestionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_ledesma_pdf(
    response: Response,
    file: UploadFile = File(...),
    session: Session = Depends(get_db),
) -> IngestionResponse:
    filename = Path(file.filename or "").name
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Se requiere un archivo con extensión .pdf.",
        )

    content = await file.read(MAX_PDF_SIZE_BYTES + 1)
    if len(content) > MAX_PDF_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="El PDF supera el límite de 20 MiB.",
        )
    if not content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="El archivo recibido no tiene una cabecera PDF válida.",
        )

    result = ingest_ledesma_pdf(
        session=session,
        filename=filename,
        pdf_bytes=content,
        storage_root=settings.storage_root,
    )
    if result.status == "rejected":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": result.error,
                "document_id": result.document_id,
                "original_file_preserved": True,
            },
        )
    if result.duplicate:
        response.status_code = status.HTTP_200_OK
        return _response(result)
    response.status_code = status.HTTP_201_CREATED
    return _response(result)
