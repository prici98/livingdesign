"""Instrumentation OpenTelemetry partagee pour les microservices LivingDesign.

Exporte les traces distribuees en OTLP HTTP vers Jaeger lorsque OTEL_EXPORTER_OTLP_ENDPOINT
est defini, propage le contexte W3C (traceparent) sur les appels httpx sortants et ajoute
l'en-tete X-Trace-Id sur chaque reponse HTTP pour faciliter le diagnostic en soutenance.
"""

import logging
import os

from fastapi import FastAPI, Request, Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter

logger = logging.getLogger(__name__)

_EXCLUDED_URLS = "health,metrics"


def _instrument_httpx_once() -> None:
    """Instrumente httpx une seule fois par processus pour propager traceparent."""
    instrumentor = HTTPXClientInstrumentor()
    if not instrumentor.is_instrumented_by_opentelemetry:
        instrumentor.instrument()


def install_tracing(
    app: FastAPI,
    *,
    service_name: str,
    otlp_endpoint: str | None = None,
    span_exporter: SpanExporter | None = None,
) -> TracerProvider:
    """Configure OpenTelemetry (FastAPI + httpx + X-Trace-Id) sur une application ASGI."""
    resource = Resource.create(
        {
            "service.name": service_name,
            "deployment.environment": os.getenv("ENVIRONMENT", "local"),
        }
    )
    provider = TracerProvider(resource=resource)

    if span_exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(span_exporter))
    else:
        raw_endpoint = otlp_endpoint if otlp_endpoint is not None else os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
        endpoint = raw_endpoint.strip()
        if endpoint:
            # Intercepte une erreur d'initialisation OTLP pour ne jamais bloquer le demarrage d'un service.
            try:
                provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
                logger.info("OpenTelemetry OTLP exporter enabled for service=%s endpoint=%s", service_name, endpoint)
            except Exception as exc:
                logger.warning("OpenTelemetry OTLP exporter disabled for service=%s: %s", service_name, exc)

    if not getattr(app.state, "_otel_tracing_installed", False):
        @app.middleware("http")
        async def _trace_id_header_middleware(request: Request, call_next) -> Response:
            response = await call_next(request)
            span_ctx = trace.get_current_span().get_span_context()
            if span_ctx.is_valid:
                response.headers["X-Trace-Id"] = f"{span_ctx.trace_id:032x}"
            return response

        FastAPIInstrumentor.instrument_app(
            app,
            tracer_provider=provider,
            excluded_urls=_EXCLUDED_URLS,
        )
        _instrument_httpx_once()
        app.state._otel_tracing_installed = True

    app.state.otel_tracer_provider = provider
    return provider
