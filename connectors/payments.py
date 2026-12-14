"""Payment links (features 11.4, 11.5, 18.15). The assistant never takes a card number by voice: it sends a link.

`Payments.create_link(amount_cents, currency, description, key) -> url`. Stripe Checkout is the first real one; it
has not been run against a Stripe account yet. A fake is provided for tests.
"""
from __future__ import annotations

import base64
import itertools

from .http import ConnectorError, arequest_json

_n = itertools.count(1)


class FakePayments:
    def __init__(self) -> None:
        self.links: list[dict] = []
        self._keys: dict[str, str] = {}

    async def create_link(self, amount_cents: int, currency: str, description: str, key: str) -> str:
        if key in self._keys:
            return self._keys[key]
        url = f"https://pay.example.test/l/{next(_n)}"
        self.links.append({"amount_cents": amount_cents, "currency": currency, "description": description, "url": url})
        self._keys[key] = url
        return url


class StripeCheckout:
    def __init__(self, secret_key: str, success_url: str, *, transport=None) -> None:
        self.key, self.success_url, self._transport = secret_key, success_url, transport

    async def create_link(self, amount_cents: int, currency: str, description: str, key: str) -> str:
        auth = base64.b64encode(f"{self.key}:".encode()).decode()
        status, data = await arequest_json(
            "POST", "https://api.stripe.com/v1/checkout/sessions",
            headers={"Authorization": f"Basic {auth}", "Idempotency-Key": key},
            body={"mode": "payment", "success_url": self.success_url, "line_items[0][quantity]": "1",
                  "line_items[0][price_data][currency]": currency.lower(),
                  "line_items[0][price_data][unit_amount]": str(int(amount_cents)),
                  "line_items[0][price_data][product_data][name]": description[:120]},
            form=True, transport=self._transport)
        if status >= 400 or not data.get("url"):
            raise ConnectorError(f"payments {status}")
        return data["url"]
