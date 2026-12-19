"""Basic service metrics (Prometheus text format at /metrics): checks per status and
latency. No labels ever carry user data."""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Histogram

__all__ = ["Metrics"]

BUCKETS = (0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 10, 15, 20)


class Metrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.segments = Counter(
            "hadith_check_segments_total",
            "Checked segments by kind (text/image) and status",
            ["kind", "status"],
            registry=self.registry,
        )
        self.requests = Counter(
            "hadith_check_requests_total",
            "Check requests by kind and outcome (ok, timeout, rejected, error)",
            ["kind", "outcome"],
            registry=self.registry,
        )
        self.latency = Histogram(
            "hadith_check_seconds",
            "End-to-end check latency by kind",
            ["kind"],
            buckets=BUCKETS,
            registry=self.registry,
        )
