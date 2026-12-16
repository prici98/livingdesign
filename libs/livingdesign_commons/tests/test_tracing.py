"""Tests unitaires de l'instrumentation OpenTelemetry partagee (livingdesign_commons.tracing)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from livingdesign_commons.tracing import install_tracing


def test_install_tracing_emits_spans_and_propagates_traceparent_header() -> None:
    exporter = InMemorySpanExporter()
    app = FastAPI()

    @app.get("/v1/ping")
    def ping() -> dict[str, str]:
        return {"pong": "ok"}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "healthy"}

    install_tracing(app, service_name="test-svc", span_exporter=exporter)
    client = TestClient(app)

    # 1. Une route metier produit un span OpenTelemetry et renvoie X-Trace-Id
    res = client.get("/v1/ping")
    assert res.status_code == 200
    trace_id_header = res.headers.get("x-trace-id")
    assert trace_id_header is not None and len(trace_id_header) == 32

    spans = exporter.get_finished_spans()
    assert len(spans) >= 1
    assert any(s.resource.attributes.get("service.name") == "test-svc" for s in spans)

    # 2. Propagation d'un en-tete W3C traceparent entrant -> meme trace_id conserve
    incoming_trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    parent_span_id = "00f067aa0ba902b7"
    propagated = client.get(
        "/v1/ping",
        headers={"traceparent": f"00-{incoming_trace_id}-{parent_span_id}-01"},
    )
    assert propagated.status_code == 200
    assert propagated.headers.get("x-trace-id") == incoming_trace_id

    # 3. Les sondes /health sont exclues pour eviter le bruit dans Jaeger
    exporter.clear()
    assert client.get("/health").status_code == 200
    assert exporter.get_finished_spans() == ()
