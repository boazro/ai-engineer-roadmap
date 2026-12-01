"""Part 13: metrics, numbers about the app that a monitoring system collects every few seconds.

Logs (part 8) and traces (Langfuse) tell the story of one request. Metrics answer "how is it
going overall?": how many requests, how many failed, how slow. Prometheus fetches them from
GET /metrics (a plain-text list of counters) every 15 s, stores them over time, and fires an
alert when a rule is true (k8s/prometheus.yaml).

Two kinds here:
- Counter: only goes up (requests so far). Prometheus turns it into a rate ("errors per second").
- Histogram: counts values into buckets (requests under 1 s, under 5 s, ...), so Prometheus
  can work out percentiles like "95% of /chat answers took under 30 s" (p95).

Labels split a metric (path="/chat", status="500"). Every label value is a separate series, so
only use values from a short, fixed list: route templates, never raw URLs or user input.
"""

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUESTS = Counter("http_requests_total", "HTTP requests, by route and status", ["path", "status"])
LATENCY = Histogram(
    "http_request_duration_seconds",
    "Time to answer a request, by route",
    ["path"],
    # The agent takes ~10-40 s, so the buckets go up to 2 minutes.
    buckets=(0.1, 0.5, 1, 2, 5, 10, 20, 30, 60, 120),
)
MODEL_FAILURES = Counter(
    "model_call_failures_total", "Model calls that failed (resilience.py)", ["temporary"]
)

# p08 part 4: what the semantic cache did per question. result is one of: hit, stored,
# bypass_<reason>, not_stored_<reason> (reasons from semantic_cache.why_not_store).
CACHE_EVENTS = Counter("semantic_cache_events_total", "Semantic cache outcomes", ["result"])
# p08 part 7: which model the router picked, and the rule that decided (router.py).
ROUTES = Counter("model_routes_total", "Questions per routed model tier", ["tier", "reason"])


def metrics_text() -> tuple[bytes, str]:
    """The /metrics page: every metric's current value, in Prometheus' text format."""
    return generate_latest(), CONTENT_TYPE_LATEST
