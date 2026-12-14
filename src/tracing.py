"""Tracing (feature 7.13): spans around actions, tool calls and outbound requests, through OpenTelemetry.

Off unless `TRACING=on` (and the opentelemetry packages are installed), so the call path never depends on it. Spans carry
names, counts and statuses only: attribute keys that could hold personal data are dropped and every string goes through
`security.mask_pii`. Export goes to `OTEL_EXPORTER_OTLP_ENDPOINT` when set (needs opentelemetry-exporter-otlp), else nowhere.
"""
from __future__ import annotations

import os
from contextlib import contextmanager

import security

_BLOCKED = ("number", "phone", "pin", "card", "name", "email", "address", "dob", "transcript", "text", "message", "token", "secret", "key")
_tracer = None


class _Noop:
    def set(self, key: str, value) -> None:
        pass


class _Live:
    def __init__(self, span) -> None:
        self.span = span

    def set(self, key: str, value) -> None:
        clean = _clean(key, value)
        if clean is not None:
            self.span.set_attribute(key, clean)


def _clean(key: str, value):
    k = key.lower()
    if any(b in k for b in _BLOCKED):
        return None
    if isinstance(value, bool) or isinstance(value, (int, float)):
        return value
    return security.mask_pii(str(value))[:80]


def setup(exporter=None) -> bool:
    """Turn tracing on if asked. `exporter` is for tests (an in-memory span exporter). Returns whether it is on."""
    global _tracer
    if os.getenv("TRACING", "").lower() not in ("on", "1", "true") and exporter is None:
        _tracer = None
        return False
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

        provider = TracerProvider(resource=Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "voice-agent")}))
        if exporter is not None:
            provider.add_span_processor(SimpleSpanProcessor(exporter))
        elif os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        _tracer = provider.get_tracer("voice-agent")
        return True
    except Exception:  # missing packages or a bad endpoint must never stop a call
        _tracer = None
        return False


@contextmanager
def span(name: str, attrs: dict | None = None):
    if _tracer is None:
        yield _Noop()
        return
    with _tracer.start_as_current_span(name) as sp:
        live = _Live(sp)
        for k, v in (attrs or {}).items():
            live.set(k, v)
        try:
            yield live
        except Exception as exc:
            sp.set_attribute("error.type", type(exc).__name__)  # the class only, never the message
            raise
