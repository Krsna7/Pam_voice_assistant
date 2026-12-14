"""SMS (Twilio REST) and email (SMTP) senders (features 8.6, 16.3, 16.4, 11.5). Not yet run against a live account.

Both take a key so a repeat does not send twice in one process. Message bodies and numbers are never logged.
"""
from __future__ import annotations

import asyncio
import base64
import smtplib
from email.message import EmailMessage

from .http import ConnectorError, arequest_json


class TwilioSms:
    def __init__(self, account_sid: str, auth_token: str, from_number: str, *, transport=None) -> None:
        self.sid, self.token, self.from_number, self._transport = account_sid, auth_token, from_number, transport
        self._sent: dict[str, str] = {}

    async def send(self, to: str, body: str, key: str) -> str:
        if key in self._sent:
            return self._sent[key]
        auth = base64.b64encode(f"{self.sid}:{self.token}".encode()).decode()
        status, data = await arequest_json(
            "POST", f"https://api.twilio.com/2010-04-01/Accounts/{self.sid}/Messages.json",
            headers={"Authorization": f"Basic {auth}"}, body={"To": to, "From": self.from_number, "Body": body},
            form=True, transport=self._transport)
        if status >= 400 or not data.get("sid"):
            raise ConnectorError(f"sms {status}")
        self._sent[key] = data["sid"]
        return data["sid"]


class SmtpEmail:
    def __init__(self, host: str, port: int, user: str, password: str, sender: str, *, smtp_cls=None) -> None:
        self.host, self.port, self.user, self.password, self.sender = host, port, user, password, sender
        self._cls = smtp_cls or smtplib.SMTP
        self._sent: dict[str, str] = {}

    def _send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, to, subject
        msg.set_content(body)
        with self._cls(self.host, self.port, timeout=8) as smtp:
            if hasattr(smtp, "starttls"):
                smtp.starttls()
            if self.user:
                smtp.login(self.user, self.password)
            smtp.send_message(msg)

    async def send(self, to: str, subject: str, body: str, key: str) -> str:
        if key in self._sent:
            return self._sent[key]
        try:
            await asyncio.to_thread(self._send, to, subject, body)
        except (OSError, smtplib.SMTPException) as exc:
            raise ConnectorError(type(exc).__name__) from exc
        self._sent[key] = f"mail-{key}"
        return self._sent[key]
