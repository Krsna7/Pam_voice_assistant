"""Generic CRM, ticketing and lookup connector: a signed JSON call to a URL the business owns (features 8.5, 17.28).

Salesforce, Zendesk, HubSpot and ServiceNow all accept this shape through their own automation (a flow, a webhook
trigger or a small adapter). Each request carries X-Timestamp and X-Signature (see security.sign), so the receiver can
verify it. Addresses go through the SSRF guard. A direct vendor connector is the same Protocol and can replace this.
"""
from __future__ import annotations

import security

from .http import ConnectorError, arequest_json


class _Base:
    def __init__(self, url: str, secret: str, *, allow_hosts: tuple[str, ...] = (), transport=None,
                 allow_http: bool = False, resolver=None, timeout: float = 6.0) -> None:
        self.url, self.secret, self.allow_hosts = url.rstrip("/"), secret, allow_hosts
        self._transport, self.allow_http, self.resolver, self.timeout = transport, allow_http, resolver, timeout

    async def _post(self, op: str, payload: dict, key: str = "") -> dict:
        import json

        body = json.dumps({"op": op, "key": key, **payload}, sort_keys=True).encode()
        ts, sig = security.sign(self.secret, body)
        status, data = await arequest_json(
            "POST", self.url, headers={"X-Timestamp": ts, "X-Signature": sig, "Idempotency-Key": key or op,
                                       "Content-Type": "application/json"},
            body=body, timeout=self.timeout, allow_hosts=self.allow_hosts, allow_http=self.allow_http,
            resolver=self.resolver, transport=self._transport)
        if status >= 400:
            raise ConnectorError(f"webhook {status}")
        return data


class WebhookTickets(_Base):
    async def create(self, fields, key):
        data = await self._post("ticket.create", {"fields": fields}, key)
        if not data.get("id"):
            raise ConnectorError("no id returned")
        return str(data["id"])

    async def get(self, ticket_id):
        return (await self._post("ticket.get", {"id": ticket_id})).get("ticket")

    async def update(self, ticket_id, fields):
        await self._post("ticket.update", {"id": ticket_id, "fields": fields}, f"upd-{ticket_id}")


class WebhookContacts(_Base):
    async def find(self, caller_key):
        return (await self._post("contact.find", {"caller": caller_key})).get("contact")

    async def upsert(self, caller_key, fields):
        await self._post("contact.upsert", {"caller": caller_key, "fields": fields}, f"up-{caller_key}")


class WebhookLookup(_Base):
    async def get(self, kind, ref):
        return (await self._post("lookup.get", {"kind": kind, "ref": ref})).get("record")


class WebhookEvents(_Base):
    """Outbound call events (8.4): at-least-once with retries and backoff, then a dead-letter file."""

    async def send(self, event: dict, *, attempts: int = 4, sleep=None) -> bool:
        import asyncio

        sleep = sleep or asyncio.sleep
        key = event.get("id") or event.get("room", "")
        for i in range(attempts):
            try:
                await self._post("event", {"event": event}, str(key))
                return True
            except ConnectorError:
                if i + 1 < attempts:
                    await sleep(min(30, 2 ** i))
        return False
