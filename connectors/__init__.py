"""Connectors: calendar, tickets, contacts, lookups, SMS and email behind one interface each (feature 17.28).

`build(config, env)` turns a profile's `connectors:` block into a `Connectors`. Secrets are read from the environment
or the token vault by NAME; the profile file never holds a key or a token.
"""
from __future__ import annotations

import os

from .base import Calendar, Connectors, Contacts, ConnectorError, Email, Event, Lookup, Payments, Sms, Tickets  # noqa: F401


def build(config: dict | None, *, environ=None, vault=None, tenant: str = "") -> Connectors:
    """`config` example: {calendar: {kind: google, calendars: {dr_lee: id}}, tickets: {kind: webhook, url_env: X, secret_env: Y},
    sms: {kind: twilio, sid_env, token_env, from_env}, email: {kind: smtp, ...}}. kind: fake works everywhere."""
    env = environ if environ is not None else os.environ
    out = Connectors()
    for kind, spec in (config or {}).items():
        spec = dict(spec or {})
        which = spec.get("kind", "fake")
        out.names[kind] = which
        if which == "fake":
            from . import fake

            setattr(out, kind, {"calendar": fake.FakeCalendar, "tickets": fake.FakeTickets, "contacts": fake.FakeContacts,
                                "lookup": fake.FakeLookup, "sms": fake.FakeSms, "email": fake.FakeEmail,
                                "payments": __import__("connectors.payments", fromlist=["x"]).FakePayments}[kind]())
        elif which == "google" and kind == "calendar":
            from .google_calendar import GoogleCalendar

            def token(vault=vault, tenant=tenant, spec=spec):
                entry = vault.get(tenant, spec.get("token_name", "google_calendar")) if vault else None
                if not entry:
                    raise ConnectorError("no calendar token")
                return entry["access_token"]

            out.calendar = GoogleCalendar(token, spec.get("calendars", {}), default=spec.get("default", "primary"))
        elif which == "webhook":
            from . import webhook

            cls = {"tickets": webhook.WebhookTickets, "contacts": webhook.WebhookContacts, "lookup": webhook.WebhookLookup}[kind]
            url, secret = env.get(spec.get("url_env", ""), ""), env.get(spec.get("secret_env", ""), "")
            if not url or not secret:
                raise ConnectorError(f"{kind}: {spec.get('url_env')} and {spec.get('secret_env')} must be set")
            setattr(out, kind, cls(url, secret))
        elif which == "twilio" and kind == "sms":
            from .messaging import TwilioSms

            out.sms = TwilioSms(env.get(spec["sid_env"], ""), env.get(spec["token_env"], ""), env.get(spec["from_env"], ""))
        elif which == "smtp" and kind == "email":
            from .messaging import SmtpEmail

            out.email = SmtpEmail(env.get(spec["host_env"], ""), int(env.get(spec.get("port_env", ""), "587") or 587),
                                  env.get(spec.get("user_env", ""), ""), env.get(spec.get("password_env", ""), ""),
                                  env.get(spec["from_env"], ""))
        elif which == "stripe" and kind == "payments":
            from .payments import StripeCheckout

            out.payments = StripeCheckout(env.get(spec["key_env"], ""), env.get(spec.get("success_url_env", ""), "https://example.com/thanks"))
        else:
            raise ConnectorError(f"unknown connector {kind}: {which}")
    return out
