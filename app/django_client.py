"""Thin async client that talks to the Django REST API."""
from typing import Any

import httpx

from .config import DJANGO_INTERNAL_URL


class DjangoAPI:
    def __init__(self, base_url: str | None = None, timeout: float = 15.0) -> None:
        self.base_url = (base_url or DJANGO_INTERNAL_URL).rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=self.base_url, timeout=timeout, follow_redirects=True
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "DjangoAPI":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def _get(self, path: str, **params: Any) -> dict:
        r = await self._client.get(path, params=params)
        r.raise_for_status()
        return r.json()

    async def _post(self, path: str, json: dict) -> dict:
        r = await self._client.post(path, json=json)
        r.raise_for_status()
        return r.json()

    async def list_devices(self, **params) -> dict:
        return await self._get("/api/devices/", **params)

    async def get_device(self, device_id: int) -> dict:
        return await self._get(f"/api/devices/{device_id}/")

    async def diff(self, device_a_id: int, device_b_id: int) -> dict:
        return await self._post(
            "/api/comparisons/diff/", {"device_a_id": device_a_id, "device_b_id": device_b_id}
        )


django_api = DjangoAPI()
