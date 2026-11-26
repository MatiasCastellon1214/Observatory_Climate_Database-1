from pydantic import BaseModel


class IngestionResponse(BaseModel):
    document_id: str
    status: str
    report_date: str | None
    source_rows: int
    daily_values: int
    monthly_values: int
    missing_values: int
    ignored_total_rows: int
    duplicate: bool
