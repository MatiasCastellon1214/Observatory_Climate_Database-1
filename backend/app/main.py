from fastapi import FastAPI

from app.api.v1.health import router as health_router
from app.api.v1.router import router as v1_router
from app.core.config import settings

app = FastAPI(
    title=settings.app_name,
    description="API del Observatorio Climático",
    version="1.0.0",
    debug=settings.debug,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.include_router(health_router)
app.include_router(v1_router, prefix=settings.api_v1_prefix)
