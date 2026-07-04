"""AI-backed device lookup endpoints.

`POST /ai/search` accepts a free-text query. The pipeline is:

  1. Try Django's REST API (DB cache).
  2. If not found, run the full Internet pipeline:
       search API (Serper / Wikipedia) → fetch pages → LLM extract.
  3. Persist the result via Django's REST API so the next request hits the
     database cache.
"""
from __future__ import annotations

import logging
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import django_client
from ..services import ai_search, search as web_search

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ai", tags=["ai"])


def _slugify(text: str) -> str:
    text = (text or "").lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:140] or "device"


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------
class SearchPayload(BaseModel):
    q: str = Field(..., min_length=1, max_length=200, description="Free-text query")
    persist: bool = Field(
        default=True,
        description="If true, save AI-discovered devices to Django (best-effort).",
    )


class SearchResponse(BaseModel):
    source: str  # "database" | "ai" | "ai_unconfirmed" | "internet" | "internet_no_sources"
    query: str
    device: dict | None = None
    confidence: float = 0.0
    urls: list[str] = []
    pipeline: list[str] = []  # ordered list of pipeline stages that ran


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.post("/search", response_model=SearchResponse)
async def search(payload: SearchPayload):
    """Look up a device. Pipeline: DB → Search API → Fetch pages → LLM extract."""
    query = payload.q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Query is required")

    pipeline: list[str] = []

    # 1. Try Django first (DB cache).
    try:
        hits = await django_client.django_api.list_devices(q=query, limit=5)
        results = hits.get("results", []) if isinstance(hits, dict) else []
        for hit in results:
            if hit.get("name", "").lower() == query.lower():
                pipeline.append("database")
                return SearchResponse(
                    source="database",
                    query=query,
                    device=hit,
                    confidence=1.0,
                    pipeline=pipeline,
                ).model_dump()
        if results:
            top = results[0]
            pipeline.append("database")
            return SearchResponse(
                source="database",
                query=query,
                device=top,
                confidence=0.85,
                pipeline=pipeline,
            ).model_dump()
    except Exception as exc:  # noqa: BLE001 — best-effort fallback
        logger.warning("Django lookup failed for %r: %s", query, exc)

    # 2. Search the internet (Serper / Wikipedia fallback).
    pipeline.append("search_api")
    docs = await web_search.collect_webpages(query, max_sources=5)
    urls = [d.url for d in docs]
    raw_texts = [f"{d.title}\n{d.text}" for d in docs]

    if not raw_texts:
        # No sources at all — fall back to pure LLM knowledge, but flag it.
        pipeline.append("llm_only_no_sources")
        try:
            ai_device = await ai_search.search_device(query)
        except ai_search.AIRuntimeError as exc:
            raise HTTPException(
                status_code=502, detail=f"AI lookup failed: {exc}"
            ) from exc
        confidence = float(ai_device.get("confidence", 0.6))
        source = "internet_no_sources" if confidence >= 0.4 else "ai_unconfirmed"
        if payload.persist and confidence >= 0.4:
            await _persist(ai_device, confidence)
        return SearchResponse(
            source=source,
            query=query,
            device=ai_device,
            confidence=confidence,
            urls=urls,
            pipeline=pipeline,
        ).model_dump()

    # 3. LLM extracts structured specs from the collected pages.
    pipeline.append("llm_extract")
    try:
        ai_device = await ai_search.search_device(
            query, sources=urls, raw_documents=raw_texts
        )
    except ai_search.AIRuntimeError as exc:
        raise HTTPException(
            status_code=502, detail=f"AI extraction failed: {exc}"
        ) from exc

    confidence = float(ai_device.get("confidence", 0.6))
    source = "internet" if confidence >= 0.4 else "ai_unconfirmed"

    # 4. Persist via Django's REST API (POST /api/devices/).
    if payload.persist and confidence >= 0.4:
        pipeline.append("persist")
        await _persist(ai_device, confidence)

    return SearchResponse(
        source=source,
        query=query,
        device=ai_device,
        confidence=confidence,
        urls=urls,
        pipeline=pipeline,
    ).model_dump()


async def _persist(ai_device: dict, confidence: float) -> None:
    """Best-effort write-through to Django. Upserts by slug."""
    slug = _slugify(f"{ai_device['brand']}-{ai_device['name']}")
    payload = {
        "brand_name": ai_device["brand"],
        "name": ai_device["name"],
        "slug": slug,
        "category": ai_device["category"],
        "released_on": ai_device.get("released_on") or None,
        "image_url": ai_device.get("image_url") or "",
        "summary": ai_device.get("summary") or "",
        "specs_data": ai_device.get("specs") or {},
        "source": "ai",
        "ai_confidence": confidence,
    }
    try:
        await django_client.django_api.upsert_device(slug, payload)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to persist AI device %r: %s", slug, exc)


@router.get("/health")
async def health():
    """Report whether the AI service is configured."""
    import os

    return {
        "configured": bool(os.getenv("GEMINI_API_KEY")),
        "model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
    }