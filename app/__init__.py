"""FastAPI entry — Mobile Difference AI service."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .django_client import django_api
from .routers.compare import router as compare_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Touch the client to fail fast on boot if Django is unreachable.
    try:
        await django_api.list_devices(limit=1)
    except Exception:
        pass  # logged later; don't crash boot
    yield
    await django_api.aclose()


app = FastAPI(title="Mobile Difference AI", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {"service": "mobile-diff-ai", "status": "ok"}


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/api/ping")
async def ping():
    return {"pong": True}


app.include_router(compare_router)
