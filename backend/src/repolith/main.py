from fastapi import FastAPI

from repolith.api.health import router as health_router


app = FastAPI(
    title="Repolith",
    version="0.1.0",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
)
app.include_router(health_router, prefix="/api")
