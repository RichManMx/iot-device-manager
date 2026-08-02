"""FastAPI entry point for IoT Device Manager."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import settings
from app.database import mongodb
from app.routers import devices, websocket


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Open and close shared infrastructure resources."""

    await mongodb.connect()
    try:
        yield
    finally:
        await mongodb.disconnect()


app = FastAPI(
    title="IoT Device Manager",
    description="Async CRUD API with MongoDB and real-time status events.",
    version="1.0.0",
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(devices.router)
app.include_router(websocket.router)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ServiceInfo(BaseModel):
    """Public service discovery payload."""

    service: str
    version: str
    docs: str


SERVICE_INFO = ServiceInfo(
    service="IoT Device Manager",
    version="1.0.0",
    docs="/docs",
)


def media_quality(accept: str, target: str) -> float:
    """Return the quality assigned to a media type by a simple Accept header."""

    target_type, _ = target.split("/", 1)
    exact: list[float] = []
    type_wildcard: list[float] = []
    any_wildcard: list[float] = []
    for item in accept.lower().split(","):
        parts = [part.strip() for part in item.split(";")]
        media_type = parts[0]
        quality = 1.0
        for parameter in parts[1:]:
            if parameter.startswith("q="):
                try:
                    quality = min(1.0, max(0.0, float(parameter[2:])))
                except ValueError:
                    quality = 0.0
        if media_type == target:
            exact.append(quality)
        elif media_type == f"{target_type}/*":
            type_wildcard.append(quality)
        elif media_type == "*/*":
            any_wildcard.append(quality)
    for matches in (exact, type_wildcard, any_wildcard):
        if matches:
            return max(matches)
    return 0.0


@app.get(
    "/",
    tags=["System"],
    response_model=ServiceInfo,
    responses={
        200: {
            "description": "Service information or the HTML dashboard",
            "content": {"text/html": {"schema": {"type": "string"}}},
        }
    },
)
async def root(request: Request) -> JSONResponse | FileResponse:
    """Serve HTML to browsers while preserving JSON service discovery."""

    accept = request.headers.get("accept", "")
    if media_quality(accept, "text/html") > media_quality(accept, "application/json"):
        return FileResponse(STATIC_DIR / "index.html", headers={"Vary": "Accept"})
    return JSONResponse(SERVICE_INFO.model_dump(), headers={"Vary": "Accept"})


@app.get("/api-info", tags=["System"], response_model=ServiceInfo)
async def api_info() -> ServiceInfo:
    """Expose a minimal service discovery response."""

    return SERVICE_INFO


@app.get("/health", tags=["System"], response_model=None)
async def health_check() -> dict[str, str] | JSONResponse:
    """Report application and MongoDB health."""

    try:
        healthy = await mongodb.ping()
    except Exception:
        healthy = False
    if not healthy:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unhealthy", "mongodb": "unavailable"},
        )
    return {"status": "healthy", "mongodb": "connected"}
