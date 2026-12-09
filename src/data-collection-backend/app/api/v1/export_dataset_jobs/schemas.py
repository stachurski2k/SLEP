from pydantic import BaseModel

from app.models.export_dataset_job import ExportFormatEnum


class ExportDatasetJobCreateRequest(BaseModel):
    original_dataset_id: int
    format: ExportFormatEnum = ExportFormatEnum.raw
