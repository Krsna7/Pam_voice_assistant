"""In-memory connectors for tests, evals and the portal's sandbox. Idempotent, with failure injection."""
from __future__ import annotations

import copy
import itertools
from datetime import datetime

from .base import ConnectorError, Event

_ids = itertools.count(1)


class _Fails:
    """`fail_next(n)` makes the next n calls raise, to test timeouts, retries and the breaker."""

    def __init__(self) -> None:
        self._fail = 0
        self.calls = 0

    def fail_next(self, n: int = 1) -> None:
        self._fail = n

    def _gate(self) -> None:
        self.calls += 1
        if self._fail > 0:
            self._fail -= 1
            raise ConnectorError("injected failure")


class FakeCalendar(_Fails):
    def __init__(self) -> None:
        super().__init__()
        self.events: dict[str, Event] = {}
        self._keys: dict[str, str] = {}

    async def busy(self, resource, start, end):
        self._gate()
        return sorted((e.start, e.end) for e in self.events.values()
                      if (not resource or e.resource == resource) and e.start < end and e.end > start)

    async def create(self, event, key):
        self._gate()
        if key in self._keys:
            return self._keys[key]
        eid = f"ev{next(_ids)}"
        stored = copy.copy(event)
        stored.id = eid
        self.events[eid] = stored
        self._keys[key] = eid
        return eid

    async def move(self, event_id, start, end):
        self._gate()
        if event_id not in self.events:
            raise ConnectorError("not found")
        self.events[event_id].start, self.events[event_id].end = start, end

    async def cancel(self, event_id):
        self._gate()
        if self.events.pop(event_id, None) is None:
            raise ConnectorError("not found")

    async def get(self, event_id):
        self._gate()
        return self.events.get(event_id)


class FakeTickets(_Fails):
    def __init__(self) -> None:
        super().__init__()
        self.items: dict[str, dict] = {}
        self._keys: dict[str, str] = {}

    async def create(self, fields, key):
        self._gate()
        if key in self._keys:
            return self._keys[key]
        tid = f"T-{next(_ids):04d}"
        self.items[tid] = {"id": tid, "status": "open", **fields}
        self._keys[key] = tid
        return tid

    async def get(self, ticket_id):
        self._gate()
        return self.items.get(ticket_id)

    async def update(self, ticket_id, fields):
        self._gate()
        if ticket_id not in self.items:
            raise ConnectorError("not found")
        self.items[ticket_id].update(fields)


class FakeContacts(_Fails):
    def __init__(self) -> None:
        super().__init__()
        self.rows: dict[str, dict] = {}

    async def find(self, caller_key):
        self._gate()
        return self.rows.get(caller_key)

    async def upsert(self, caller_key, fields):
        self._gate()
        self.rows.setdefault(caller_key, {}).update(fields)


class FakeLookup(_Fails):
    def __init__(self, data: dict[str, dict[str, dict]] | None = None) -> None:
        super().__init__()
        self.data = data or {}

    async def get(self, kind, ref):
        self._gate()
        return self.data.get(kind, {}).get(str(ref).lower())


class FakeSms(_Fails):
    def __init__(self) -> None:
        super().__init__()
        self.sent: list[tuple[str, str]] = []
        self._keys: dict[str, str] = {}

    async def send(self, to, body, key):
        self._gate()
        if key in self._keys:
            return self._keys[key]
        self.sent.append((to, body))
        self._keys[key] = f"sms{next(_ids)}"
        return self._keys[key]


class FakeEmail(_Fails):
    def __init__(self) -> None:
        super().__init__()
        self.sent: list[tuple[str, str, str]] = []
        self._keys: dict[str, str] = {}

    async def send(self, to, subject, body, key):
        self._gate()
        if key in self._keys:
            return self._keys[key]
        self.sent.append((to, subject, body))
        self._keys[key] = f"mail{next(_ids)}"
        return self._keys[key]
