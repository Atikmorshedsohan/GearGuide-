"""Web-search + page-fetch helpers.

This module is the "Search Internet → Collect Webpages" half of the pipeline.
It exposes two public functions:

* `discover_sources(query, limit=6)` — returns a de-duplicated list of URLs
  that probably contain the device's official spec sheet. Uses Serper
  (Google) when `SERPER_API_KEY` is configured, otherwise falls back to
  Wikipedia's REST `opensearch` + summary endpoints (free, no key).

* `fetch_pages(urls, max_chars=20000)` — async-concurrent `httpx` GETs with
  polite headers, stripping HTML to plain text. Returns a list of
  `SourceDoc(url, title, text)` items capped at `max_chars` per document.
"""
from __future__ import annotations

import asyncio
import html
import logging
import os
import re
from dataclasses import dataclass

import httpx

logger = logging.getLogger(__name__)

SERPER_URL = "https://google.serper.dev/search"
WIKI_SEARCH_URL = "https://en.wikipedia.org/w/api.php"
UA = "Mozilla/5.0 (compatible; MobileDiffBot/0.2; +https://example.com/bot)"


@dataclass
class SourceDoc:
    url: str
    title: str
    text: str


# ---------------------------------------------------------------------------
# Step 1: discover candidate URLs
# ---------------------------------------------------------------------------
async def discover_sources(query: str, limit: int = 6) -> list[dict]:
    """Return a list of {url, title, source} dicts for the query.

    Strategy:
      1. If SERPER_API_KEY is set, query Google (Serper) and pull organic
         results + the "knowledge graph" official site if present.
      2. Else, fall back to Wikipedia (free).
    """
    serper_key = os.getenv("SERPER_API_KEY", "").strip()
    if serper_key:
        try:
            return await _discover_via_serper(query, serper_key, limit)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Serper search failed (%s); falling back to Wikipedia", exc)

    try:
        return await _discover_via_wikipedia(query, limit)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Wikipedia fallback also failed: %s", exc)
        return []


async def _discover_via_serper(query: str, api_key: str, limit: int) -> list[dict]:
    headers = {"X-API-KEY": api_key, "Content-Type": "application/json"}
    payload = {"q": query + " specifications", "num": min(limit * 2, 20), "gl": "us", "hl": "en"}
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(SERPER_URL, headers=headers, json=payload)
        r.raise_for_status()
        data = r.json()

    out: list[dict] = []
    seen: set[str] = set()

    # Knowledge graph: usually points to the official manufacturer page.
    kg = data.get("knowledgeGraph") or {}
    kg_url = kg.get("website") or kg.get("link")
    if kg_url and kg_url not in seen:
        out.append({"url": kg_url, "title": kg.get("title") or query, "source": "serper.kg"})
        seen.add(kg_url)

    # Organic results: filter to manufacturer + major review sites.
    preferred_domains = (
        "apple.com", "samsung.com", "google.com", "oneplus.com", "xiaomi.com",
        "sony.com", "microsoft.com", "dell.com", "lenovo.com", "hp.com",
        "gsmarena.com", "phonearena.com", "tomsguide.com", "theverge.com",
        "engadget.com", "cnet.com", "wikipedia.org",
    )
    for item in data.get("organic", []):
        url = item.get("link")
        if not url or url in seen:
            continue
        domain = (url.split("/")[2] if "://" in url else url).lower()
        if any(d in domain for d in preferred_domains) or len(out) < limit:
            out.append({"url": url, "title": item.get("title") or query, "source": "serper"})
            seen.add(url)
        if len(out) >= limit:
            break

    return out[:limit]


async def _discover_via_wikipedia(query: str, limit: int) -> list[dict]:
    """Free fallback: use Wikipedia's opensearch to find candidate pages."""
    params = {
        "action": "opensearch",
        "search": query,
        "limit": str(limit),
        "namespace": "0",
        "format": "json",
    }
    async with httpx.AsyncClient(timeout=15.0, headers={"User-Agent": UA}) as client:
        r = await client.get(WIKI_SEARCH_URL, params=params)
        r.raise_for_status()
        data = r.json()

    # opensearch shape: [query, [titles], [descriptions], [urls]]
    titles = data[1] if len(data) > 1 else []
    urls = data[3] if len(data) > 3 else []
    out: list[dict] = []
    for title, url in zip(titles, urls):
        if not url:
            continue
        out.append({"url": url, "title": title, "source": "wikipedia"})
    return out


# ---------------------------------------------------------------------------
# Step 2: fetch + extract plain text
# ---------------------------------------------------------------------------
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _html_to_text(raw: str) -> str:
    """Lightweight HTML → plain text. Drops tags, decodes entities, collapses whitespace."""
    raw = re.sub(r"<script.*?</script>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    raw = re.sub(r"<style.*?</style>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    raw = _TAG_RE.sub(" ", raw)
    raw = html.unescape(raw)
    raw = _WS_RE.sub(" ", raw).strip()
    return raw


async def fetch_pages(
    urls: list[str], max_chars: int = 20_000, concurrency: int = 4
) -> list[SourceDoc]:
    """GET each URL concurrently and convert HTML to plain text."""
    sem = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(
        timeout=25.0,
        follow_redirects=True,
        headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.5"},
    ) as client:

        async def _one(url: str) -> SourceDoc | None:
            async with sem:
                try:
                    r = await client.get(url)
                    if r.status_code >= 400:
                        logger.debug("fetch %s -> %s", url, r.status_code)
                        return None
                    ctype = r.headers.get("content-type", "").lower()
                    body = r.text if "html" in ctype or "json" in ctype else r.text
                    text = _html_to_text(body)
                    if len(text) > max_chars:
                        text = text[:max_chars]
                    title_match = re.search(r"<title>(.*?)</title>", body, flags=re.IGNORECASE | re.DOTALL)
                    title = html.unescape(title_match.group(1)).strip() if title_match else url
                    return SourceDoc(url=url, title=title, text=text)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("fetch %s failed: %s", url, exc)
                    return None

        results = await asyncio.gather(*(_one(u) for u in urls))
    return [d for d in results if d and d.text]


# ---------------------------------------------------------------------------
# Step 3: glue — discover + fetch in one call
# ---------------------------------------------------------------------------
async def collect_webpages(query: str, max_sources: int = 5) -> list[SourceDoc]:
    """Convenience: discover URLs for `query`, fetch them, return text docs."""
    sources = await discover_sources(query, limit=max_sources)
    urls = [s["url"] for s in sources]
    if not urls:
        return []
    docs = await fetch_pages(urls)
    by_url = {s["url"]: s.get("source", "web") for s in sources}
    for d in docs:
        d.__dict__["origin"] = by_url.get(d.url, "web")
    return docs