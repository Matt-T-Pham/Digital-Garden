"""Main Django Ninja API router and OpenAPI 3.1 configuration."""

from collections.abc import Callable
from functools import wraps
from typing import Any

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponseBase
from ninja import NinjaAPI, Schema

from content.api import router as content_router


def require_debug_for_docs(
    view_func: Callable[..., HttpResponseBase],
) -> Callable[..., HttpResponseBase]:
    """Restrict interactive OpenAPI docs and raw schema endpoints to DEBUG mode."""

    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        if not settings.DEBUG:
            raise Http404
        return view_func(request, *args, **kwargs)

    return _wrapped


class HealthResponse(Schema):
    """Health check response payload."""

    status: str


api = NinjaAPI(
    title="Digital Garden API",
    version="0.1.0",
    description="Single-tenant portfolio and digital garden API powered by Django Ninja.",
    docs_url="/docs",
    openapi_url="/openapi.json",
    docs_decorator=require_debug_for_docs,
)
api.add_router("", content_router)


@api.get("/health", response=HealthResponse, tags=["system"], operation_id="health_check")
def health_check(request: HttpRequest) -> HealthResponse:
    """Return service liveness status for container and edge health probes."""
    return HealthResponse(status="ok")
