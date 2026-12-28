"""Klient HTTP model-service: lista modeli języków, podmiana modelu i ustawienia fabryczne.

Backend łączy się z model-service po sieci Dockera (MODEL_SERVICE_URL). Token administratora
(MODEL_SERVICE_ADMIN_TOKEN) zna tylko backend; przeglądarka nie może zapisywać modeli, bo nginx
frontendu przepuszcza pod /model-service/api/v1/models/ tylko GET.
"""
import os

import httpx

MODEL_SERVICE_URL = os.getenv("MODEL_SERVICE_URL", "http://localhost:5001")
MODEL_SERVICE_ADMIN_TOKEN = os.getenv("MODEL_SERVICE_ADMIN_TOKEN", "")

READ_TIMEOUT_SECONDS = 10.0
REPLACE_TIMEOUT_SECONDS = 120.0  # wczytanie nowego modelu
RESET_TIMEOUT_SECONDS = 300.0  # pobranie wszystkich modeli z wydania GitHub i wczytanie


class ModelServiceUnavailableError(Exception):
    """model-service nie odpowiada."""


class ModelServiceError(Exception):
    """model-service odrzucił żądanie; status i opis z jego odpowiedzi."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class ModelServiceClient:
    def __init__(self, base_url: str = MODEL_SERVICE_URL, admin_token: str = MODEL_SERVICE_ADMIN_TOKEN,
                 transport: httpx.AsyncBaseTransport | None = None):
        self._base_url = base_url.rstrip("/")
        self._admin_token = admin_token
        self._transport = transport

    async def _request(self, method: str, path: str, timeout: float, admin: bool = False, **kwargs) -> object:
        headers = {"Authorization": f"Bearer {self._admin_token}"} if admin else {}
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout,
                                         transport=self._transport) as client:
                response = await client.request(method, path, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise ModelServiceUnavailableError(f"model-service ({self._base_url}) nie odpowiada: {exc}") from exc
        if response.is_error:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise ModelServiceError(response.status_code, str(detail))
        return response.json()

    async def list_models(self) -> list[dict]:
        return await self._request("GET", "/api/v1/models", READ_TIMEOUT_SECONDS)

    async def replace_model(self, language: str, filename: str, content: bytes) -> dict:
        files = {"package": (filename or f"{language}.zip", content, "application/zip")}
        return await self._request("PUT", f"/api/v1/models/{language}", REPLACE_TIMEOUT_SECONDS,
                                   admin=True, files=files)

    async def factory_reset(self) -> list[dict]:
        return await self._request("POST", "/api/v1/models/factory-reset", RESET_TIMEOUT_SECONDS, admin=True)
