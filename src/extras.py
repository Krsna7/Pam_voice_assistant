"""The per-call action layer and the actions that are not bookings (Phases 4 and 6).

`build_layer(state, profile)` makes the ActionLayer for one call: connectors from the profile, booking actions,
lookups, tickets, payment links, texts, intake submission, account changes, consent. Each is tiered, verified,
confirmed where it writes, idempotent and audited by `actions.py`.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone

import actions
from actions import Declined
import booking
import callers
import guardrails
import intake as intake_engine
import messages
import security
import selfservice
import spoken
from connectors import build as build_connectors
from connectors.base import Connectors, ConnectorError


def _text_ok(body: str) -> str:
    return security.mask_pii(str(body or ""))[:320]


def build_layer(state, profile, connectors: Connectors | None = None, *, vault=None, clock=None, limits=None) -> actions.ActionLayer:
    conns = connectors if connectors is not None else build_connectors(profile.connectors, vault=vault, tenant=profile.tenant_id)
    layer = actions.ActionLayer(state, conns, tiers_allowed=profile.actions.tiers, caller_key=state.caller_key, limits=limits)
    limits_cfg = profile.actions.daily_limits

    def add(spec):
        if spec.name in limits_cfg:
            spec.daily_limit = limits_cfg[spec.name]
        layer.register(spec)

    if profile.booking.enabled and conns.calendar is not None:
        for spec in booking.build_actions(profile, clock=clock):
            add(spec)
    look = selfservice.lookup_action(profile)
    if look is not None and conns.lookup is not None:
        add(look)

    async def create_ticket(args, env):
        fields = {"subject": str(args.get("subject", ""))[:120], "details": _text_ok(args.get("details", "")),
                  "tenant": env.tenant, "verified": bool(env.state.verified)}
        tid = await env.connectors.tickets.create(fields, f"tk-{env.state.room}-{abs(hash(fields['subject'])) % 10**8}")
        env.state.open_case = tid
        return {"ticket_id": tid}

    if conns.tickets is not None:
        add(actions.ActionSpec("create_ticket", "write", create_ticket, verify="none", confirm=False, connector="tickets",
                               read_back=lambda a: "I'll open a ticket"))

    async def submit_intake(args, env):
        run = env.state.intake_run
        if run is None or intake_engine.missing_required(run):
            raise Declined("incomplete", "some required answers are missing")
        rid = intake_engine.save(run, env.state)
        if rid is None:
            raise ConnectorError("not saved")
        run.saved_id = rid
        out = {"intake_id": rid, "line": run.spec.complete_line}
        if run.spec.ticket and env.connectors.tickets is not None:
            try:
                out["ticket_id"] = await env.connectors.tickets.create(
                    {"subject": run.spec.name, "details": _text_ok(intake_engine.readback(run)), "tenant": env.tenant,
                     "score": intake_engine.score(run.spec, run.answers)}, f"in-{rid}")
            except ConnectorError:
                out["ticket_note"] = "ticket not created; the form is saved"
        env.state.resolved.append(run.spec.id)
        return out

    add(actions.ActionSpec("submit_intake", "write", submit_intake, verify="none", connector="intake",
                           read_back=lambda a: "what you have told me. Is that all correct?", visible=("intake_id", "line", "ticket_id", "ticket_note")))

    async def payment_link(args, env):
        amount = selfservice._amount(args.get("amount"))
        approved = {env.state.payable} if env.state.payable is not None else set()
        approved |= guardrails.Offers.from_profile(profile).amounts
        if amount is None or amount <= 0 or amount not in approved:
            raise Declined("amount_not_approved", "only the amount from the lookup can be paid; say you cannot send a link for another amount")
        if not env.state.caller_e164:
            raise Declined("no_number", "there is no number to send to; offer to take their number or a person")
        url = await env.connectors.payments.create_link(int(round(amount * 100)), str(args.get("currency", "usd")),
                                                        str(args.get("description", "Payment"))[:80], f"pay-{env.state.room}-{amount}")
        await env.connectors.sms.send(env.state.caller_e164, f"{profile.name}: pay securely here: {url}", f"payl-{env.state.room}-{amount}")
        return {"sent": True}

    if conns.payments is not None and conns.sms is not None:
        add(actions.ActionSpec("send_payment_link", "money", payment_link, verify="step_up" if profile.actions.step_up != "none" else "caller_id",
                               connector="payments", read_back=lambda a: f"a secure payment link for {a.get('amount')} dollars, sent to the number you are calling from. Is that right?"))

    async def send_link(args, env):
        url = profile.links.get(str(args.get("link_id", "")))
        if not url or not env.state.caller_e164:
            raise Declined("no_link", "that link is not available; offer to read the address or a person")
        await env.connectors.sms.send(env.state.caller_e164, f"{profile.name}: {url}", f"link-{env.state.room}-{args.get('link_id')}")
        return {"sent": True}

    async def text_summary(args, env):
        if not env.state.caller_e164:
            raise Declined("no_number", "there is no number to send to; offer to take their number or a person")
        await env.connectors.sms.send(env.state.caller_e164, _text_ok(recap_text(env.state, profile)), f"sum-{env.state.room}")
        return {"sent": True}

    async def email_summary(args, env):
        addr = str(args.get("address", "")).strip().lower()
        if not re.match(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$", addr):
            raise Declined("bad_address", "that does not look like an email; ask them to spell it again")
        await env.connectors.email.send(addr, f"Your call with {profile.name}", _text_ok(recap_text(env.state, profile)), f"mail-{env.state.room}")
        return {"sent": True}

    if conns.sms is not None:
        add(actions.ActionSpec("send_link", "write", send_link, verify="none", connector="sms", confirm=False))
        add(actions.ActionSpec("text_summary", "write", text_summary, verify="none", connector="sms",
                               read_back=lambda a: "a text summary to the number you are calling from. Is that right?"))
    if conns.email is not None:
        add(actions.ActionSpec("email_summary", "write", email_summary, verify="none", connector="email",
                               read_back=lambda a: f"an email summary to {spoken.say_email(a.get('address', ''))}. Is that right?"))

    async def account_change(args, env):
        kind = str(args.get("kind", "")).lower()
        if kind not in profile.account_changes:
            raise Declined("not_allowed", "that change cannot be made by phone; offer a person")
        value = str(args.get("value", "")).strip()[:160]
        if kind == "email" and not re.match(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$", value):
            raise Declined("bad_value", "that value is not valid; ask again")
        if kind == "phone":
            import tools

            value = tools.normalize_phone_number(value)
        if not value or security.has_card_number(value):  # a card number is never an account detail
            raise Declined("bad_value", "that value is not valid; ask again")
        await env.connectors.contacts.upsert(env.state.caller_key, {kind: value})
        return {"changed": kind}

    if conns.contacts is not None and profile.account_changes:
        add(actions.ActionSpec("account_change", "write", account_change, verify="step_up" if profile.actions.step_up != "none" else "caller_id",
                               connector="contacts", read_back=lambda a: f"change your {a.get('kind')} to {a.get('value')}. Is that right?"))

    async def consent(args, env):
        topic = str(args.get("topic", ""))
        if topic not in profile.consent.topics:
            raise Declined("unknown_topic")
        granted = bool(args.get("granted"))
        rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tenant": env.tenant, "room": env.state.room,
               "caller": env.state.caller_key, "topic": topic, "granted": granted}
        if not messages._append(messages._tenant_file(messages._dir("CONSENT_DIR", "data/consent"), env.tenant), rec):
            raise ConnectorError("not saved")
        env.state.consents[topic] = granted
        return {"recorded": topic, "granted": granted}

    if profile.consent.topics:
        add(actions.ActionSpec("record_consent", "write", consent, verify="none", confirm=False, connector="consent"))
    return layer


def recap_text(state, profile) -> str:
    """What was done on this call, built in code from state (feature 20.20): the model cannot embellish it."""
    done = []
    if state.messages_taken:
        done.append("we saved your message")
    if state.intake_run is not None and getattr(state.intake_run, "saved_id", ""):
        done.append(f"we recorded your {state.intake_run.spec.name.lower()} request")
    if getattr(state, "open_case", ""):
        done.append(f"we opened case {state.open_case}")
    if getattr(state, "layer", None) is not None and state.layer.counts["ok"] and not done:
        done.append("we completed your request")
    line = f"{profile.name}: thanks for calling."
    if done:
        line += " Today " + " and ".join(done) + "."
    return line
