"""Google Calendar over REST, with the minimum scope (calendar.events + freebusy). Not yet run against Google.

Idempotency: the event id is derived from the booking key (hex is valid in Google's id alphabet), so a repeat insert
returns 409 and is treated as success. Tokens come from a callable so the vault and refresh logic stay outside.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from .base import Event
from .http import ConnectorError, arequest_json

API = "https://www.googleapis.com/calendar/v3"


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class GoogleCalendar:
    def __init__(self, token, calendars: dict[str, str], *, default: str = "primary", transport=None) -> None:
        """`token()` returns a current access token. `calendars` maps a resource name to a calendar id."""
        self._token, self.calendars, self.default, self._transport = token, calendars, default, transport

    def _cal(self, resource: str) -> str:
        return self.calendars.get(resource, self.default)

    async def _call(self, method: str, path: str, body=None, ok=(200,)):
        status, data = await arequest_json(method, API + path, headers={"Authorization": f"Bearer {self._token()}"},
                                           body=body, transport=self._transport)
        if status not in ok:
            raise ConnectorError(f"google {status}")
        return status, data

    async def busy(self, resource, start, end):
        cal = self._cal(resource)
        _, data = await self._call("POST", "/freeBusy", {"timeMin": _iso(start), "timeMax": _iso(end),
                                                         "items": [{"id": cal}]})
        blocks = data.get("calendars", {}).get(cal, {}).get("busy", [])
        return sorted((_parse(b["start"]), _parse(b["end"])) for b in blocks)

    async def create(self, event: Event, key: str) -> str:
        eid = hashlib.sha1(key.encode()).hexdigest()  # 40 hex chars: valid and stable
        body = {"id": eid, "summary": event.title, "location": event.location, "description": event.notes,
                "start": {"dateTime": _iso(event.start)}, "end": {"dateTime": _iso(event.end)}}
        status, _ = await self._call("POST", f"/calendars/{self._cal(event.resource)}/events", body, ok=(200, 409))
        return eid  # 409 means this booking already exists: the first try won

    async def move(self, event_id, start, end, resource: str = ""):
        await self._call("PATCH", f"/calendars/{self._cal(resource)}/events/{event_id}",
                         {"start": {"dateTime": _iso(start)}, "end": {"dateTime": _iso(end)}})

    async def cancel(self, event_id, resource: str = ""):
        await self._call("DELETE", f"/calendars/{self._cal(resource)}/events/{event_id}", ok=(200, 204, 410))

    async def get(self, event_id, resource: str = ""):
        status, data = await self._call("GET", f"/calendars/{self._cal(resource)}/events/{event_id}", ok=(200, 404))
        if status == 404 or data.get("status") == "cancelled":
            return None
        return Event(title=data.get("summary", ""), start=_parse(data["start"]["dateTime"]),
                     end=_parse(data["end"]["dateTime"]), resource=resource, id=event_id,
                     location=data.get("location", ""), notes=data.get("description", ""))
