"""Low-cardinality Prometheus metrics for the 14 e-commerce microservices."""

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from starlette.responses import Response

LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

HTTP_REQUESTS_TOTAL = Counter(
    "ecommerce_http_requests_total",
    "Total application HTTP requests processed by service and request class",
    ["service", "request_class", "method", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "ecommerce_http_request_duration_seconds",
    "Application HTTP request duration in seconds",
    ["service", "request_class"],
    buckets=LATENCY_BUCKETS,
)

HTTP_IN_FLIGHT = Gauge(
    "ecommerce_http_requests_in_flight",
    "Current number of in-flight application requests per service",
    ["service"],
)

SERVICE_CHAIN_DURATION_SECONDS = Histogram(
    "ecommerce_service_chain_duration_seconds",
    "End-to-end service-chain execution duration measured at the API Gateway",
    ["chain", "priority_class"],
    buckets=LATENCY_BUCKETS,
)

DOWNSTREAM_REQUESTS_TOTAL = Counter(
    "ecommerce_downstream_requests_total",
    "Service-to-service HTTP calls between microservices",
    ["source_service", "target_service", "status_code"],
)


def metrics_response() -> Response:
    """Render Prometheus text exposition format."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
