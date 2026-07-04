"""AI-powered device-lookup service (Google Gemini).

Falls back to a Gemini model when a device isn't already in Django's Postgres
database. The result is normalized into a `Device`-shaped JSON object that
the Django layer can persist + serve.

Two strategies:

* `search_device(query)`  — single-device lookup, returns a normalised dict
                             ready to be saved via Django's REST API.
* `search_device(query, raw_documents=[...])` — grounded extraction that
                             cites the supplied webpage text as primary
                             evidence.

Set `GEMINI_API_KEY` in the environment (or in `.env`) to enable. When the
key is missing or the API errors, the helpers raise `AIRuntimeError`.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)

GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent"
)
DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


class AIRuntimeError(RuntimeError):
    """Raised when the AI lookup cannot produce a result."""


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """You are a device-specification research assistant.

Your job: given a free-text query that names a consumer device (phone, tablet,
laptop, wearable, headphones), return a single JSON object describing that
device. Treat the query as the user's best guess at the model name — use
publicly-available information from official manufacturer pages and major
review sites to identify the correct product.

Return ONLY valid JSON (no markdown fences, no preamble, no commentary) with
exactly this schema:

{
  "brand":           "<canonical brand name, e.g. 'Apple'>",
  "name":            "<canonical model name, e.g. 'iPhone 15 Pro'>",
  "category":        "phone" | "tablet" | "laptop" | "watch" | "headphone",
  "released_on":     "YYYY-MM-DD" or null,
  "summary":         "<2-3 sentence plain-English description>",
  "image_url":       "<official press image URL>" or "",
  "confidence":      0.0-1.0,
  "specs": {
    "chipset":        "...",
    "display":        "...",
    "battery_mah":    "...",
    "main_camera_mp": "...",
    "ram_gb":         "...",
    "storage_gb":     "...",
    "os":             "...",
    "weight_g":       "..."
  }
}

Rules:
* Use null (not the string "null") for unknown fields.
* All spec values are strings; the Django schema coerces them to numbers
  where it can.
* If you cannot confidently identify the device, set confidence < 0.4 and
  still return your best guess rather than refusing.
"""


def _user_prompt(query: str) -> str:
    return (
        f"Device query from the user: {query!r}\n\nReturn the JSON object only."
    )


# ---------------------------------------------------------------------------
# Low-level Gemini call
# ---------------------------------------------------------------------------
def _api_key() -> str:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise AIRuntimeError("GEMINI_API_KEY is not configured")
    return key


async def _call_gemini(query: str) -> dict[str, Any]:
    """Hit Gemini's REST generateContent endpoint and parse the JSON reply."""
    model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
    url = f"{GEMINI_URL.format(model=model)}?key={_api_key()}"

    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [
            {"role": "user", "parts": [{"text": _user_prompt(query)}]}
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
            "maxOutputTokens": 2048,
        },
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        r = await client.post(url, json=payload)
        if r.status_code != 200:
            raise AIRuntimeError(f"Gemini API {r.status_code}: {r.text[:300]}")
        data = r.json()

    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AIRuntimeError(f"Unexpected Gemini response shape: {exc}") from exc

    return _extract_json(text)


# ---------------------------------------------------------------------------
# Grounded extraction — context = real webpages
# ---------------------------------------------------------------------------
async def _call_gemini_with_context(
    query: str, documents: list[str]
) -> dict[str, Any]:
    """Grounded variant: prepend the collected webpage text as primary evidence."""
    model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
    url = f"{GEMINI_URL.format(model=model)}?key={_api_key()}"

    max_per_doc = 6_000
    joined = "\n\n---\n\n".join(
        f"[DOC {i + 1}]\n{d[:max_per_doc]}" for i, d in enumerate(documents)
    )
    user_text = (
        f"Device query from the user: {query!r}\n\n"
        "Below are web pages that may contain the specifications. "
        "Use them as the PRIMARY source of truth. If a spec is not present "
        "in any document, set it to null and lower your `confidence`.\n\n"
        f"=== CONTEXT ===\n{joined}\n=== END CONTEXT ===\n\n"
        "Return the JSON object only."
    )

    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
            "maxOutputTokens": 2048,
        },
    }

    async with httpx.AsyncClient(timeout=90.0) as client:
        r = await client.post(url, json=payload)
        if r.status_code != 200:
            raise AIRuntimeError(f"Gemini API {r.status_code}: {r.text[:300]}")
        data = r.json()

    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AIRuntimeError(f"Unexpected Gemini response shape: {exc}") from exc
    return _extract_json(text)


# ---------------------------------------------------------------------------
# JSON extraction (defends against stray prose around the JSON)
# ---------------------------------------------------------------------------
def _extract_json(text: str) -> dict[str, Any]:
    """Find the first {...} block in `text` and parse it as JSON."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fenced:
        candidate = fenced.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise AIRuntimeError(f"No JSON object found in AI reply: {text[:200]!r}")
        candidate = text[start : end + 1]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise AIRuntimeError(f"AI returned invalid JSON: {exc}") from exc


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------
def _normalise(
    raw: dict[str, Any], original_query: str, source_urls: list[str] | None = None
) -> dict[str, Any]:
    """Coerce the AI's output to a Django-friendly shape."""
    brand = (raw.get("brand") or "").strip()
    name = (raw.get("name") or original_query).strip()
    category = (raw.get("category") or "phone").strip().lower()
    if category not in {"phone", "tablet", "laptop", "watch", "headphone"}:
        category = "phone"

    try:
        confidence = float(raw.get("confidence") or 0.6)
    except (TypeError, ValueError):
        confidence = 0.6
    confidence = max(0.0, min(1.0, confidence))

    specs = raw.get("specs") or {}
    if not isinstance(specs, dict):
        specs = {}

    urls = list(raw.get("source_urls") or [])
    if source_urls:
        for u in source_urls:
            if u not in urls:
                urls.append(u)

    return {
        "brand": brand or "Unknown",
        "name": name,
        "category": category,
        "released_on": raw.get("released_on") or None,
        "summary": (raw.get("summary") or "").strip(),
        "image_url": (raw.get("image_url") or "").strip(),
        "confidence": confidence,
        "source_urls": urls,
        "specs": {k: ("" if v is None else str(v)) for k, v in specs.items()},
    }


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------
async def search_device(
    query: str,
    *,
    sources: list[str] | None = None,
    raw_documents: list[str] | None = None,
) -> dict[str, Any]:
    """Look up a single device by free-text query.

    Two flavours:
      * No `raw_documents` — pure LLM knowledge (no internet step).
      * With `raw_documents` — extract structured specs from the supplied
        webpage text (grounded mode, lower hallucination).
    """
    if not query or not query.strip():
        raise AIRuntimeError("Empty query")

    if raw_documents:
        raw = await _call_gemini_with_context(query.strip(), raw_documents)
    else:
        raw = await _call_gemini(query.strip())

    return _normalise(raw, query.strip(), sources or [])


async def search_devices_bulk(queries: list[str]) -> list[dict[str, Any]]:
    """Best-effort lookup of multiple queries. Skips ones that fail."""
    out: list[dict[str, Any]] = []
    for q in queries:
        try:
            out.append(await search_device(q))
        except AIRuntimeError as exc:
            logger.warning("AI lookup failed for %r: %s", q, exc)
    return out