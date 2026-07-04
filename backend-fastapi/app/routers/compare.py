"""Compare + recommend endpoints powered by Django's REST API."""
from fastapi import APIRouter, HTTPException, Query

from ..django_client import django_api

router = APIRouter(prefix="", tags=["compare"])


@router.get("/devices")
async def list_devices(
    brand: str | None = Query(None, description="Brand slug, e.g. apple"),
    category: str | None = Query(None, description="phone / tablet / laptop / wearable"),
    q: str | None = Query(None, description="Free-text search across name + brand"),
    limit: int = Query(25, ge=1, le=100),
):
    """Proxy to Django `/api/devices/` (LimitOffset pagination) and cap at `limit`."""
    params: dict = {"limit": limit, "offset": 0}
    if brand:
        params["brand"] = brand
    if category:
        params["category"] = category
    if q:
        params["q"] = q
    return await django_api.list_devices(**params)


@router.get("/devices/{device_id}")
async def get_device(device_id: int):
    try:
        return await django_api.get_device(device_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"upstream error: {exc}") from exc


@router.post("/compare")
async def compare(payload: dict):
    try:
        a = int(payload["device_a_id"])
        b = int(payload["device_b_id"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=422,
            detail="Body must be {device_a_id: int, device_b_id: int}",
        )
    if a == b:
        raise HTTPException(status_code=422, detail="Choose two different devices.")
    try:
        return await django_api.diff(a, b)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"upstream error: {exc}") from exc
