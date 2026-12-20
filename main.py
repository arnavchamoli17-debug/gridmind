"""FastAPI application entrypoint for GRIDMIND."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.data_layer import router as data_layer_router
from app.api.explain import router as explain_router
from app.api.forecast import router as forecast_router
from app.api.grid_battery import router as grid_battery_router
from app.api.optimization import router as optimization_router
from app.api.simulation import router as simulation_router
from app.config import settings
from app.database import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema on startup."""
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="AI-Powered Urban Energy Intelligence Platform & Grid Digital Twin",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(data_layer_router, prefix=settings.api_prefix)
app.include_router(forecast_router, prefix=settings.api_prefix)
app.include_router(grid_battery_router, prefix=settings.api_prefix)
app.include_router(simulation_router, prefix=settings.api_prefix)
app.include_router(simulation_router)
app.include_router(optimization_router, prefix=settings.api_prefix)
app.include_router(optimization_router)
app.include_router(explain_router, prefix=settings.api_prefix)
app.include_router(explain_router)


@app.get("/health", tags=["System"])
def health_check() -> dict[str, str]:
    """Basic health check endpoint."""
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}
