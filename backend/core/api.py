"""Main Django Ninja API router and OpenAPI 3.1 configuration."""

from django.http import HttpRequest
from ninja import NinjaAPI, Schema


class HealthResponse(Schema):
    """Health check response payload."""

    status: str


api = NinjaAPI(
    title="Digital Garden API",
    version="0.1.0",
    description="Single-tenant portfolio and digital garden API powered by Django Ninja.",
    docs_url="/docs",
    openapi_url="/openapi.json",
)


@api.get("/health", response=HealthResponse, tags=["system"])
def health_check(request: HttpRequest) -> HealthResponse:
    """Return service liveness status for container and edge health probes."""
    return HealthResponse(status="ok")
