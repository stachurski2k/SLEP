from pydantic import BaseModel

from modules.learning.domain.value_objects import SignLanguage


class LanguageModelResponse(BaseModel):
    """Stan modelu jednego języka w model-service."""

    language: SignLanguage
    loaded: bool
    num_classes: int
    faiss_size: int
    manifest: dict | None  # manifest pakietu: źródło enkodera i słownika, glosy, data publikacji
