from pydantic import BaseModel, Field

from app.api.v1.datasets.schemas import DatasetName


class ImportDatasetJobCreateRequest(BaseModel):
    # Key of the zip uploaded through POST /s3/upload-url, under dataset-imports/.
    archive_filepath: str
    archive_name: str = Field(min_length=1)
    dataset_name: DatasetName
    dataset_description: str = ""
