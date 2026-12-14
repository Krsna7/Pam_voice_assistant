"""Tools for Phases 3 to 6: dates, intake, booking, lookups, troubleshooting, step-up, links and consent.

Every tool is a thin shell: it passes the model's words to code and returns a short fixed-shape string. Anything that
changes something goes through `ActionLayer.run`, so tiers, verification, confirmation, idempotency and audit apply.
`ext_tools_for(profile)` offers only the tools this business has configured, which also keeps the model's tool list
short (feature 17.29: the gated tools are never reachable any other way).
"""
from __future__ import annotations

import logging
from datetime import datetime

from livekit.agents import RunContext, function_tool

import dates
import guardrails
import intake as intake_engine
import selfservice
import spoken
import stepup as stepup_mod
from tools import _state, _transfer, normalize_phone_number

logger = logging.getLogger("phone-assistant")


async def _act(ctx, name: str, args: dict, token: str = "") -> str:
    state = _state(ctx)
    layer = state.layer
    if layer is None or name not in layer.specs:
        return "unavailable: this is not set up; offer a message or a person"
    res = await layer.run(name, {k: v for k, v in args.items() if v not in (None, "")}, confirm_token=str(token or "").strip())
    return res.for_model()


# ------------------------------------------------------------------ dates and read-back
@function_tool
async def resolve_date(ctx: RunContext, text: str) -> str:
    """Turn what the caller said ("next Friday", "tomorrow morning", "the 15th") into a real date. Always read the
    result back to the caller. Never work out dates yourself."""
    state = _state(ctx)
    tz = None
    if state.profile is not None and state.profile.hours is not None:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(state.profile.hours.timezone)
    r = dates.resolve(text, datetime.now(tz))
    if r is None:
        return "unclear: ask the caller for the day and the month"
    return f"date={r.day.isoformat()}; say: {r.said}" + ("; this could mean another day, so confirm it" if r.ambiguous else "")


@function_tool
async def say_back(ctx: RunContext, kind: str, value: str) -> str:
    """The right spoken form of a value to read back: kind is phone, email, name, date, time, money or digits."""
    return spoken.read_back(str(kind), str(value))


# ------------------------------------------------------------------ booking (all through the action layer)
@function_tool
async def check_availability(ctx: RunContext, service: str = "", when: str = "", resource: str = "", party_size: int = 0, more: bool = False) -> str:
    """Open times for a service. `when` is what the caller said ("tomorrow morning"). Offer only what this returns."""
    return await _act(ctx, "check_availability", {"service": service, "when": when, "resource": resource, "party_size": party_size, "more": more})


@function_tool
async def book_appointment(ctx: RunContext, service: str, start: str, name: str, phone: str = "", resource: str = "", party_size: int = 0,
                           notes: str = "", reference: str = "", confirm_token: str = "") -> str:
    """Book one of the times check_availability returned (`start` exactly as given). Call once to get the read-back,
    then again with confirm_token after the caller says yes."""
    return await _act(ctx, "book_appointment", {"service": service, "start": start, "name": name, "phone": phone, "resource": resource,
                                                "party_size": party_size, "notes": notes, "reference": reference}, confirm_token)


@function_tool
async def book_series(ctx: RunContext, service: str, start: str, name: str, repeat: str = "weekly", count: int = 4, resource: str = "", confirm_token: str = "") -> str:
    """Book a repeating series (repeat: weekly, biweekly or monthly). All visits must be free or none are booked."""
    return await _act(ctx, "book_series", {"service": service, "start": start, "name": name, "repeat": repeat, "count": count, "resource": resource}, confirm_token)


@function_tool
async def my_bookings(ctx: RunContext, phone: str = "") -> str:
    """The caller's upcoming bookings."""
    return await _act(ctx, "my_bookings", {"phone": phone})


@function_tool
async def reschedule_booking(ctx: RunContext, booking_id: str, start: str, phone: str = "", confirm_token: str = "") -> str:
    """Move one of the caller's bookings to a time check_availability returned."""
    return await _act(ctx, "reschedule_booking", {"booking_id": booking_id, "start": start, "phone": phone}, confirm_token)


@function_tool
async def cancel_booking(ctx: RunContext, booking_id: str, phone: str = "", confirm_token: str = "") -> str:
    """Cancel one of the caller's bookings."""
    return await _act(ctx, "cancel_booking", {"booking_id": booking_id, "phone": phone}, confirm_token)


@function_tool
async def join_waitlist(ctx: RunContext, name: str, phone: str, service: str = "", when: str = "", resource: str = "", confirm_token: str = "") -> str:
    """Put the caller on the waitlist when nothing suits them; they are texted if an opening comes up."""
    n = normalize_phone_number(phone)
    if not n:
        return "invalid_number: ask for the full number"
    return await _act(ctx, "join_waitlist", {"name": name, "phone": n, "service": service, "when": when, "resource": resource}, confirm_token)


@function_tool
async def register_class(ctx: RunContext, class_id: str, name: str, seats: int = 1, confirm_token: str = "") -> str:
    """Register the caller for a class, tour or event that has limited seats."""
    return await _act(ctx, "register_class", {"class_id": class_id, "name": name, "seats": seats}, confirm_token)


@function_tool
async def undo_last(ctx: RunContext, confirm_token: str = "") -> str:
    """Undo the last change made in this call (for example, cancel the booking just made), after the caller confirms."""
    layer = _state(ctx).layer
    return (await layer.undo_last(str(confirm_token or "").strip())).for_model() if layer else "unavailable"


# ------------------------------------------------------------------ intake
def _intake_prompt(run, nxt) -> str:
    done, total = intake_engine.progress(run)
    return f"ask ({done + 1} of {total}): {nxt.ask}" + (f" [choices: {', '.join(nxt.choices)}]" if nxt.choices else "") + \
        (" [read it back letter by letter]" if nxt.spell else "")


@function_tool
async def start_intake(ctx: RunContext, intake_id: str) -> str:
    """Start one of the business's forms (a quote, a claim, a repair request, a lead). Then ask what it returns."""
    state = _state(ctx)
    spec = next((i for i in (state.profile.intakes if state.profile else []) if i.id == str(intake_id).strip().lower()), None)
    if spec is None:
        return "unknown_form"
    if state.intake_run is not None and not state.intake_run.saved_id and state.intake_run.spec.id != spec.id:
        state.intake_run.skipped.add("_parked")  # digression stack: the earlier form is parked, not lost (20.13)
        state.parked_intake = state.intake_run
    state.intake_run = intake_engine.start(spec)
    state.intents.append(spec.id)
    nxt = intake_engine.next_field(state.intake_run)
    return _intake_prompt(state.intake_run, nxt)


@function_tool
async def record_answer(ctx: RunContext, value: str, field_id: str = "") -> str:
    """Record the caller's answer to the current form question (or `field_id` to correct an earlier one). Pass their
    words as heard. The result says what to ask next, or to ask again."""
    state = _state(ctx)
    run = state.intake_run
    if run is None:
        return "no_form_started"
    out = intake_engine.answer(run, value, str(field_id or "").strip(), phone=normalize_phone_number)
    if out.status == "invalid":
        return f"invalid: {out.error}. Ask again in different words."
    if out.status == "unknown_field":
        return "unknown_question"
    if out.status == "urgent":
        rule = out.urgent
        state.intake_urgent = rule.level
        line = rule.line or state.profile.safety.spoken_line()
        if rule.level == "emergency":
            state.safety_events += 1
            line = (line + " " + state.profile.safety.spoken_line()).strip()
        if rule.route and state.may_route():
            result = await _transfer(ctx, rule.route, reason="sensitive", summary=f"Urgent {run.spec.name.lower()} request")
            return f"urgent: say this first: {line} Transfer result: {result}"
        return f"urgent: say this first: {line} Then offer a person or a message."
    if out.status == "collected":
        return ("all_collected: read back, then ask if it is all correct: " + intake_engine.readback(run) +
                ". If yes, call submit_intake; if not, call record_answer with the field_id to fix.")
    return _intake_prompt(run, out.next)


@function_tool
async def skip_question(ctx: RunContext) -> str:
    """The caller does not want to answer the current optional question."""
    run = _state(ctx).intake_run
    if run is None:
        return "no_form_started"
    if not intake_engine.skip(run):
        return "required: this one is needed; explain why and ask again, or offer a person"
    nxt = intake_engine.next_field(run)
    return _intake_prompt(run, nxt) if nxt else "all_collected: read it back and confirm"


@function_tool
async def submit_intake(ctx: RunContext, confirm_token: str = "") -> str:
    """Save the finished form after the caller confirms the read-back. Call once for the read-back, then with confirm_token."""
    state = _state(ctx)
    run = state.intake_run
    if run is None:
        return "no_form_started"
    missing = intake_engine.missing_required(run)
    if missing:
        return f"incomplete: still need {', '.join(missing)}"
    out = await _act(ctx, "submit_intake", {"form": run.spec.id, "answers": sorted(run.answers.items())}, confirm_token)
    if out.startswith("ok"):
        score = intake_engine.score(run.spec, run.answers)
        if run.spec.hot_score and score >= run.spec.hot_score and run.spec.hot_route and state.may_route():
            out += f"; hot lead: offer to connect them now ({run.spec.hot_route})"
    return out


# ------------------------------------------------------------------ lookups, troubleshooting, privacy, step-up
@function_tool
async def lookup_record(ctx: RunContext, kind: str, reference: str) -> str:
    """Look up an order, bill, outage or ticket by its number or address. Read back only the fields returned."""
    return await _act(ctx, "lookup_record", {"kind": kind, "ref": reference})


@function_tool
async def privacy_ok(ctx: RunContext) -> str:
    """Call after the caller says it is fine to talk about private details now."""
    _state(ctx).privacy_ok = True
    return "ok"


@function_tool
async def troubleshoot(ctx: RunContext, script_id: str, answer: str = "") -> str:
    """Walk a troubleshooting script one step at a time. First call: script_id only. Then pass the caller's answer."""
    state = _state(ctx)
    profile = state.profile
    run = state.script_run
    if run is None or run.script.id != str(script_id).strip().lower():
        script = next((s for s in (profile.scripts if profile else []) if s.id == str(script_id).strip().lower()), None)
        if script is None:
            return "unknown_script"
        state.script_run, say = selfservice.start_script(script)
        state.intents.append(script.id)
        return f"say: {say}"
    status, say, route = selfservice.advance(run, answer)
    if status == "say":
        return f"say: {say}"
    if status == "unclear":
        return f"say again, in other words: {say}"
    if status == "resolved":
        state.resolved.append(run.script.id)
        return f"resolved: {say}"
    if route and state.may_route():
        result = await _transfer(ctx, route, reason="failed_twice", summary=f"Troubleshooting '{run.script.name}' did not fix it", state=state)
        return f"escalate: {say} Transfer result: {result}"
    return f"escalate: {say or 'Offer to connect them with a person or take a message.'}"


@function_tool
async def step_up_send_code(ctx: RunContext) -> str:
    """Text a one-time code to the number the caller is calling from, before a sensitive action."""
    state = _state(ctx)
    su = state.stepup
    if su is None or su.kind != "code":
        return "not_needed"
    return "sent: ask them to read the code" if await su.send_code(state.caller_e164) else "unavailable: offer a person"


@function_tool
async def step_up_check(ctx: RunContext, value: str) -> str:
    """Check the PIN, date of birth or one-time code the caller gives. Never repeat it back."""
    state = _state(ctx)
    su = state.stepup
    if su is None or not su.required():
        return "not_needed"
    result = await su.check(value)
    if result == "locked":
        return "locked: do not try again; offer a person"
    return result if result != "wrong" else f"wrong: {stepup_mod.MAX_TRIES - su.tries} tries left"


# ------------------------------------------------------------------ messages, links, consent
@function_tool
async def send_payment_link(ctx: RunContext, amount: float, description: str = "Payment", confirm_token: str = "") -> str:
    """Text a secure payment link for an amount you looked up. Never ask for or take card numbers on the phone."""
    return await _act(ctx, "send_payment_link", {"amount": amount, "description": description}, confirm_token)


@function_tool
async def send_link(ctx: RunContext, link_id: str) -> str:
    """Text the caller one of the business's own links (a form, a map, a policy)."""
    return await _act(ctx, "send_link", {"link_id": link_id})


@function_tool
async def text_summary(ctx: RunContext, confirm_token: str = "") -> str:
    """Offer and send a short text summary of what was done to the number the caller is calling from."""
    return await _act(ctx, "text_summary", {}, confirm_token)


@function_tool
async def email_summary(ctx: RunContext, address: str, confirm_token: str = "") -> str:
    """Email a short summary to an address the caller spelled and confirmed."""
    return await _act(ctx, "email_summary", {"address": address}, confirm_token)


@function_tool
async def create_ticket(ctx: RunContext, subject: str, details: str) -> str:
    """Open a support ticket with a short subject and the details the caller gave (no card numbers or health details)."""
    return await _act(ctx, "create_ticket", {"subject": subject, "details": details})


@function_tool
async def account_change(ctx: RunContext, kind: str, value: str, confirm_token: str = "") -> str:
    """Change a detail on the caller's account (kinds are listed in your instructions), after step-up verification."""
    state = _state(ctx)
    p = state.profile
    if kind == "cancel" and p is not None and p.retention_route:  # a person makes the save offer (feature 11.12)
        result = await _transfer(ctx, p.retention_route, reason="requested", summary="Caller wants to cancel", state=state)
        return f"handoff: {result}"
    return await _act(ctx, "account_change", {"kind": kind, "value": value}, confirm_token)


@function_tool
async def record_consent(ctx: RunContext, topic: str, granted: bool) -> str:
    """Log that the caller agreed or declined one of the business's consent topics. Ask the exact line first."""
    return await _act(ctx, "record_consent", {"topic": topic, "granted": bool(granted)})


@function_tool
async def offer_info(ctx: RunContext, offer_id: str = "") -> str:
    """The business's current offers and prices (the only ones you may mention)."""
    state = _state(ctx)
    offers = guardrails.Offers.from_profile(state.profile).active if state.profile else []
    if offer_id:
        offers = [o for o in offers if o.id == offer_id]
    if not offers:
        return "none"
    return " | ".join(f"{o.id}: {guardrails.clean_tool_text(o.text)}" + (f" ({o.price})" if o.price else "") +
                      (f" Conditions: {o.conditions}" if o.conditions else "") for o in offers)


def ext_tools_for(profile) -> list:
    out = [resolve_date, say_back] if (profile.booking.enabled or profile.intakes) else []
    c = profile.connectors
    if profile.booking.enabled and "calendar" in c:
        out += [check_availability, book_appointment, my_bookings, reschedule_booking, cancel_booking, undo_last]
        if profile.booking.waitlist:
            out.append(join_waitlist)
        if profile.booking.max_series > 1:
            out.append(book_series)
        if profile.booking.classes:
            out.append(register_class)
    if profile.intakes:
        out += [start_intake, record_answer, skip_question, submit_intake]
    if profile.lookups and "lookup" in c:
        out.append(lookup_record)
        if any(l.sensitive for l in profile.lookups):
            out.append(privacy_ok)
    if profile.scripts:
        out.append(troubleshoot)
    if profile.actions.step_up != "none":
        out.append(step_up_check)
        if profile.actions.step_up == "code":
            out.append(step_up_send_code)
    if "payments" in c and "sms" in c:
        out.append(send_payment_link)
    if profile.links and "sms" in c:
        out.append(send_link)
    if "sms" in c:
        out.append(text_summary)
    if "email" in c:
        out.append(email_summary)
    if "tickets" in c:
        out.append(create_ticket)
    if profile.account_changes and "contacts" in c:
        out.append(account_change)
    if profile.consent.topics:
        out.append(record_consent)
    if profile.guardrails.offers:
        out.append(offer_info)
    return out
