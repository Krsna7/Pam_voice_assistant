"""The connector interfaces (feature 17.28). A fake must pass the same contract tests as a real one.

Every method is async, takes an idempotency `key` on writes (a repeat with the same key returns the first result),
and raises `ConnectorError` on failure. Nothing here logs caller data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable

from .http import ConnectorError  # noqa: F401  (re-exported)


@dataclass
class Event:
    title: str
    start: datetime
    end: datetime
    resource: str = ""  # provider, room, technician, table
    attendee: str = ""
    notes: str = ""
    location: str = ""
    id: str = ""
    series: str = ""  # shared by recurring events


@runtime_checkable
class Calendar(Protocol):
    async def busy(self, resource: str, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]: ...
    async def create(self, event: Event, key: str) -> str: ...
    async def move(self, event_id: str, start: datetime, end: datetime) -> None: ...
    async def cancel(self, event_id: str) -> None: ...
    async def get(self, event_id: str) -> Event | None: ...


@runtime_checkable
class Tickets(Protocol):
    async def create(self, fields: dict, key: str) -> str: ...
    async def get(self, ticket_id: str) -> dict | None: ...
    async def update(self, ticket_id: str, fields: dict) -> None: ...


@runtime_checkable
class Contacts(Protocol):
    async def find(self, caller_key: str) -> dict | None: ...
    async def upsert(self, caller_key: str, fields: dict) -> None: ...


@runtime_checkable
class Lookup(Protocol):
    """Read-only status lookups: order, ticket, bill, outage. `kind` is one of the profile's lookup names."""

    async def get(self, kind: str, ref: str) -> dict | None: ...


@runtime_checkable
class Sms(Protocol):
    async def send(self, to: str, body: str, key: str) -> str: ...


@runtime_checkable
class Email(Protocol):
    async def send(self, to: str, subject: str, body: str, key: str) -> str: ...


@runtime_checkable
class Payments(Protocol):
    async def create_link(self, amount_cents: int, currency: str, description: str, key: str) -> str: ...


@dataclass
class Connectors:
    """What a call can reach. A missing kind is None, and the tool for it is not offered."""

    calendar: Calendar | None = None
    tickets: Tickets | None = None
    contacts: Contacts | None = None
    lookup: Lookup | None = None
    sms: Sms | None = None
    email: Email | None = None
    payments: Payments | None = None
    names: dict = field(default_factory=dict)  # kind -> connector kind, for logs
