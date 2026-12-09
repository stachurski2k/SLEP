from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.export_dataset_job import ExportDatasetJobStatusEnum, ExportFormatEnum
from app.schemas.user import UserRefSchema


class ExportDatasetJobSchema(BaseModel):
    id: int
    original_dataset_id: int | None
    status: ExportDatasetJobStatusEnum
    format: ExportFormatEnum
    created_at: datetime
    updated_at: datetime
    error_message: str | None
    exported_dataset_id: int | None
    created_by: UserRefSchema | None = None

    model_config = ConfigDict(from_attributes=True)


class ExportDatasetJobListItemSchema(ExportDatasetJobSchema):
    dataset_name: str
    # Bytes of the exported zip; None before the export is done or for older exports.
    size_bytes: int | None = None
