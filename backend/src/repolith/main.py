from fastapi import FastAPI

from repolith.api.health import router as health_router
from repolith.api.projects import router as projects_router
from repolith.api.snapshots import router as snapshots_router


app = FastAPI(
    title="Repolith",
    version="0.1.0",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
)
app.include_router(health_router, prefix="/api")
app.include_router(projects_router, prefix="/api")
app.include_router(snapshots_router, prefix="/api")
