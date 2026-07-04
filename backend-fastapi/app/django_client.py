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

    async def create_device(self, payload: dict) -> dict:
        """POST a new device. Django must expose a writable /api/devices/ view."""
        r = await self._client.post("/api/devices/", json=payload)
        r.raise_for_status()
        return r.json()

    async def upsert_device(self, slug: str, payload: dict) -> dict:
        """PATCH if a device with this slug exists, otherwise POST it.

        Defensive: never trust the API filter blindly — re-check the returned
        rows have the exact slug we asked for before issuing a PATCH.
        """
        hits = await self._get("/api/devices/", slug=slug)
        results = hits.get("results", []) if isinstance(hits, dict) else []
        match = next((r for r in results if r.get("slug") == slug), None)
        if match:
            device_id = match["id"]
            r = await self._client.patch(f"/api/devices/{device_id}/", json=payload)
            r.raise_for_status()
            return r.json()
        r = await self._client.post("/api/devices/", json=payload)
        r.raise_for_status()
        return r.json()

    async def upsert_brand(self, name: str, slug: str | None = None) -> dict:
        """GET-or-create a brand via Django's REST API."""
        import re as _re
        slug = slug or _re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
        try:
            hits = await self._get("/api/brands/", slug=slug)
            results = hits.get("results", []) if isinstance(hits, dict) else []
            if results:
                return results[0]
            r = await self._client.post("/api/brands/", json={"name": name, "slug": slug})
            r.raise_for_status()
            return r.json()
        except Exception:
            # POST not allowed or other error — return a stub so callers can proceed.
            return {"id": None, "name": name, "slug": slug}

    async def diff(self, device_a_id: int, device_b_id: int) -> dict:
        return await self._post(
            "/api/comparisons/diff/", {"device_a_id": device_a_id, "device_b_id": device_b_id}
        )


django_api = DjangoAPI()
