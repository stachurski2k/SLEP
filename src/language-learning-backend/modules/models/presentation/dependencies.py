from ..infrastructure.model_service_client import ModelServiceClient


def get_model_service_client() -> ModelServiceClient:
    return ModelServiceClient()
