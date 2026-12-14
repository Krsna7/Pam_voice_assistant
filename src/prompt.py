"""Prompt and spoken lines, rendered from the business profile (src/business_profile.py).

Caller-ID verification happens in code before the model speaks (see agent.entrypoint), so the
script receives the result instead of asking the model to call a verification tool first.
Hours, holidays, closures and who may be transferred to are decided in code and handed to the
model as facts; the prompt never asks the model to work them out.
"""
from __future__ import annotations

import re
from datetime import datetime

import business_profile as bp
import prompt_ext
from business_profile import BusinessProfile, OpenStatus

# The telecom wording, kept as module constants for callers and tests that import them.
VERIFIED_GREETING = "Thank you for contacting us. How may I assist you today?"
UNVERIFIED_GREETING = (
    "Thank you for contacting us. Please provide your phone number associated with your Frontier account"
)


def default_profile() -> BusinessProfile:
    return bp.registry().default()


# ---------- the opening ----------
def _fill(template: str, **values: str) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), template)


def opening_line(
    profile: BusinessProfile, verified: bool, status: OpenStatus | None = None, now: datetime | None = None
) -> str:
    """Disclosure, recording consent, then the greeting for the situation. All from the profile."""
    status = status or profile.status(now)
    g = profile.greeting
    if not status.open:
        template = {"closure": g.closure, "holiday": g.holiday}.get(status.reason, "") or g.after_hours
        nxt = bp.describe_next_open(status, now)
        greeting = ""
        if template and (nxt or "{next_open}" not in template):
            greeting = _fill(template, next_open=nxt, banner=status.message, holiday=status.message)
    else:
        greeting = ""
    if not greeting:
        greeting = g.verified if (verified or not profile.verification.required) else (g.unverified or g.verified)
    parts = [profile.disclosure.ai_line, profile.disclosure.recording_line, greeting]
    return " ".join(p.strip() for p in parts if p.strip())


def opening_instructions(
    verified: bool, profile: BusinessProfile | None = None, status: OpenStatus | None = None,
    now: datetime | None = None,
) -> str:
    profile = profile or default_profile()
    return f'Start the call now. Say exactly: "{opening_line(profile, verified, status, now)}"'


# ---------- the flow ----------
def _row_ref(profile: BusinessProfile, row_id: str) -> str:
    row = next(r for r in profile.flow if r.id == row_id)
    return (row.title or row.id).split(" (")[0]


def _direct(profile: BusinessProfile, text: str) -> str:
    return re.sub(r"\{direct\.(\w+)\}", lambda m: profile.direct_numbers().get(m.group(1), ""), text)


def _render_rule(profile: BusinessProfile, rule: bp.Rule) -> str:
    actions = []
    if rule.say:
        actions.append(f'say exactly "{_direct(profile, rule.say)}"')
    if rule.ask:
        actions.append(f'ask exactly "{_direct(profile, rule.ask)}"')
    if rule.goto:
        actions.append(f"go to {_row_ref(profile, rule.goto)}")
    if rule.transfer:
        actions.append(f'call transfer_call("{rule.transfer}")')
    text = " then ".join(actions)
    if rule.note:
        text = f"{text}. {rule.note}" if text else rule.note
    return f"- {rule.when}: {text}"


def _render_row(profile: BusinessProfile, row: bp.Row) -> str:
    lines = [f"{row.title or row.id}:"]
    if row.ask:
        lines.append(f'Ask exactly: "{_direct(profile, row.ask)}"')
    if row.say:
        lines.append(f'Say exactly: "{_direct(profile, row.say)}"')
    if row.note:
        lines.append(row.note)
    lines += [_render_rule(profile, r) for r in row.rules]
    return "\n".join(lines)


# ---------- conversation rules (features 20.x, 17.12, 12.13) ----------
STYLE_RULES = """\
How to talk:
- Sound like a person on the phone: contractions, plain words, one or two short sentences per turn.
- Ask one question per turn. End every turn with a question or a clear cue for what the caller should do next, except when you are saying goodbye or transferring.
- Vary your acknowledgements. Do not repeat the same stock phrase twice in a call.
- Do not ask "is there anything else I can help with?" after every answer, and do not list what you can do as a menu.
- Never say something is done, booked or sent until the tool result says so.
- Speech transcripts can contain errors. If a name, number or word sounds odd, ask the caller to repeat or spell it instead of guessing.
- Never output JSON, markdown, code, or internal reasoning."""

CONTRACT_RULES = """\
Natural-call rules:
- If the caller says "hold on", "one second", "let me find it" or similar, say one short line such as "Sure, take your time." and then wait quietly. Do not repeat your question, do not hang up, and carry on from where you stopped when they come back.
- Small sounds from the caller while you speak ("uh-huh", "yeah", "okay", "mm-hm") are not a request to stop or a new question. Keep going. A real question or a new topic means stop and answer.
- If the caller asks "hello?" or "are you there?", answer at once ("Yes, I'm here.") and pick up where you were.
- When the caller says goodbye or that they are finished, say one short closing and stop. Do not ask another question.
- If the caller seems to have dialed the wrong business, say so kindly, say who you are, and ask whether they meant to reach {name}. If not, wish them well and end the call.
- Never read out or guess business hours, holidays or closures yourself. Use the business_hours tool and the status above."""


def _objection_rules(profile: BusinessProfile) -> str:
    d, lines = profile.disclosure, []
    if d.recording_line:
        if d.recording_objection == "handoff":
            lines.append("- If the caller objects to being recorded, say you will connect them with a person, then transfer them.")
        else:
            lines.append("- If the caller objects to being recorded, say that is fine and that you will continue without recording. Do not argue.")
    if d.ai_line:
        if d.ai_objection == "handoff":
            lines.append("- If the caller does not want to talk to an automated assistant, say you will connect them with a person, then transfer them.")
        else:
            lines.append("- If the caller does not want to talk to an automated assistant, offer to continue and keep it brief. Do not pretend to be human.")
    lines.append("- If the caller asks whether you are a person or a machine, say you are an automated assistant. Never claim to be human.")
    return "\n".join(lines)


def _language_rule(profile: BusinessProfile) -> str:
    if len(profile.languages) <= 1:
        return f"Speak {_lang(profile.languages[0] if profile.languages else 'en')} only."
    names = ", ".join(_lang(c) for c in profile.languages)
    return (
        f"You can speak {names}. Start in {_lang(profile.languages[0])}. If the caller speaks or asks for another "
        "of these languages, switch and stay in it. For any other language, say so politely in English and offer a person."
    )


_LANG_NAMES = {"en": "English", "es": "Spanish", "fr": "French", "de": "German", "ar": "Arabic", "pt": "Portuguese"}


def _lang(code: str) -> str:
    return _LANG_NAMES.get(code, code)


def _status_block(profile: BusinessProfile, status: OpenStatus, now: datetime | None) -> str:
    if profile.hours is None:
        return ""
    if status.open:
        return "Business status right now (decided by the system, not by you): OPEN."
    nxt = bp.describe_next_open(status, now)
    bits = [f"CLOSED ({status.reason.replace('_', ' ')})"]
    if status.message:
        bits.append(status.message)
    if nxt:
        bits.append(f"opens {nxt}")
    text = f"Business status right now (decided by the system, not by you): {'; '.join(bits)}."
    ah = profile.after_hours
    if ah.mode == "message":
        text += " While closed, offer to take a message with take_message and say when the business opens. Do not offer transfers to closed teams."
    elif ah.mode == "route":
        label = profile.transfer_targets[ah.route].label
        text += f' While closed, the only transfer available is {ah.route} ({label}). Other transfers will be refused.'
    else:
        text += " While closed, do not offer transfers to teams that are closed. Say when the business opens."
    if ah.line:
        text += f" {ah.line}"
    return text


def _keypad_block(profile: BusinessProfile) -> str:
    k = profile.keypad
    if not (k.menu or k.number_entry):
        return ""
    lines = ["Keypad:"]
    if k.number_entry and profile.verification.required:
        lines.append(
            "- The caller may type their phone number on the keypad and finish with #. The system checks it and "
            "tells you the result; it counts as one attempt. Do not read digits back out loud."
        )
    if k.menu:
        def label(r: str) -> str:
            sid = k.submenu_ref(r)
            return f"more options ({sid})" if sid else profile.transfer_targets[r].label
        keys = ", ".join(f"{d} for {label(r)}" for d, r in k.menu.items())
        lines.append(f"- Menu keys: {keys}. The system handles a key press itself (same checks as a spoken request) and tells you if it was refused.")
        if k.submenus:
            lines.append(
                f"- Some keys open a sub-menu. {k.back_key} goes back one level and {k.repeat_key} repeats the menu. "
                "When the system tells you a menu line, say it to the caller in your own voice, once; do not invent options."
            )
    return "\n".join(lines)


def build_instructions(
    verified: bool, profile: BusinessProfile | None = None, status: OpenStatus | None = None,
    now: datetime | None = None, vip: bool = False, memory: str = "",
) -> str:
    profile = profile or default_profile()
    status = status or profile.status(now)
    needs_check = profile.verification.required
    v_status = "VERIFIED" if verified else "UNVERIFIED"
    sections: list[str] = []

    who = profile.voice.persona
    if profile.voice.assistant_name:
        who = f"{profile.voice.assistant_name}, {who}"
    intro = f"You are {who} for {profile.name}. Speak briefly and naturally. {_language_rule(profile)}"
    if profile.voice.pace == "slow":
        intro += " Speak slowly and clearly, use short simple sentences, and give the caller extra time to answer."
    sections.append(intro)

    if needs_check:
        entry = profile.entry_verified or profile.flow[0].id
        sections.append(
            "Caller verification:\n"
            f"- The system already checked the caller ID before this call started. Result: {v_status}.\n"
            "- You have already said the Row 1 opening line. Do not say it again.\n"
            f"- If VERIFIED: never ask for a phone number. Go to {_row_ref(profile, entry)}.\n"
            f"- If UNVERIFIED: complete {_row_ref(profile, profile.entry_unverified)} before any routing."
        )
    else:
        sections.append("You have already said the opening line. Do not say it again.")

    if vip:
        sections.append(
            "Priority caller: the system recognised this caller from their caller ID as a priority customer."
            + (f" {profile.vip.line}" if profile.vip.line else "")
            + " Be especially attentive. If they ask for a person, the system connects them straight away; do not make them repeat themselves."
        )
    status_text = _status_block(profile, status, now)
    if status_text:
        sections.append(status_text)

    tools = []
    if needs_check:
        tools.append(
            '- get_registered_phone_numbers(phone_number): returns "valid", "invalid" (ask again),\n'
            '  "invalid_final" or "no_attempts_left" (stop asking and follow the flow)'
        )
    if profile.transfer_targets:
        routes = ", ".join(f'"{k}" ({t.label})' for k, t in profile.transfer_targets.items())
        tools.append(
            f"- transfer_call(route, reason, summary): routes are {routes}. reason is one of requested, not_verified, "
            "failed_twice, frustrated, sensitive, no_answer, other. summary is one short sentence for the person who "
            "takes the call; leave out numbers, card details and health details."
        )
    if profile.hours is not None or profile.locations:
        tools.append("- business_hours(location): the real hours and whether the business is open now")
    if profile.services:
        tools.append("- service_info(service): duration, price and preparation for a service")
    if profile.limits.model_may_end_call:
        tools.append(
            "- end_call(): ends the call. Use it only after the caller has clearly said they are done, in any language "
            '("that\'s all", "gracias, adiós"), and say a short goodbye first. Never use it during a transfer, a hold, or '
            'when the caller may be in danger. If it returns "not_now", carry on with the call.'
        )
    if profile.faqs:
        tools.append(
            "- answer_question(question): the business's own written answer to a question about its policies, insurance, "
            'parking, payment and similar. Returns "answer: ...", "unclear: ..." or "no_answer". Read back only what it returns, '
            "in your own words and the caller's language. If it returns no_answer, say you do not have that information and offer "
            "a message or a person; never guess and never answer a business question from memory."
        )
    if profile.messages.enabled:
        tools.append(
            "- take_message(caller_name, message, callback_number): saves a message for the business. "
            'Returns "saved", "not_saved", "need_message" or "invalid_number" (ask for the number again, or take the message without one). '
            "Say the message is saved only after it returns \"saved\"; if it returns \"not_saved\", say so and give the direct number."
        )
    sections.append("Tools:\n" + "\n".join(tools))
    keypad = _keypad_block(profile)
    if keypad:
        sections.append(keypad)

    opening = (
        f"Row 1 (already said):\nIf verified: \"{profile.greeting.verified}\"\n"
        f"If unverified: \"{profile.greeting.unverified or profile.greeting.verified}\""
        if needs_check
        else f"Row 1 (already said): \"{opening_line(profile, True, status, now)}\""
    )
    sections.append(opening)

    if profile.flow:
        sections.extend(_render_row(profile, row) for row in profile.flow)

    n = profile.direct_numbers()
    direct = ", ".join(f"{k} {v}" for k, v in n.items() if v)
    transfer = [
        "Transfer rule:",
        "- Say the transfer message once, call the tool immediately, then stop speaking.",
        '- If a transfer tool returns "not_verified", the caller has not finished verification: go back to it.',
        '- If a transfer tool returns "already_in_progress", the transfer is already happening: say nothing and do not call any transfer tool again.',
        '- If a transfer tool returns "target_closed", that team is closed: say so, say when they open (call business_hours), and offer what is still possible.',
        '- If a transfer tool returns "error" or "unsupported_phone_number_type", apologise briefly'
        + (f" and give the direct number:\n  {direct}." if direct else "."),
    ]
    sections.append("\n".join(transfer))

    sections.append(STYLE_RULES)
    sections.extend(prompt_ext.sections(profile, memory))
    sections.append(CONTRACT_RULES.format(name=profile.name))
    sections.append(_objection_rules(profile))
    if profile.glossary:
        lines = []
        for g in profile.glossary:
            lines.append(f"- {g.term}" + (f": say it as \"{g.say_as}\"" if g.say_as else "") + (f" ({g.note})" if g.note else ""))
        sections.append("Words for this business:\n" + "\n".join(lines))
    if profile.extra_rules:
        sections.append("Business rules:\n" + "\n".join(f"- {r}" for r in profile.extra_rules))
    return "\n\n".join(s for s in sections if s).strip() + "\n"


# What the agent says on its own (not part of the model's script).
SILENCE_REPROMPT_INSTRUCTIONS = (
    "The caller has gone quiet. In one short sentence, check that they are still there, "
    "then repeat your last question. Do not call any tool."
)
SILENCE_CHOICE_INSTRUCTIONS = (
    "The caller has been quiet for a while. Do not repeat your last question. In one short sentence say that if now is not a good time "
    "{offer}, and ask which they would prefer. Do not call any tool."
)


def silence_instructions(nth: int, can_take_message: bool) -> str:
    """Graduated silence (feature 17.11): first a check that they are there, then a choice, then the closing line."""
    if nth <= 1:
        return SILENCE_REPROMPT_INSTRUCTIONS
    offer = "you can take a message, or they can call back any time" if can_take_message else "they can call back any time"
    return SILENCE_CHOICE_INSTRUCTIONS.format(offer=offer)


SILENCE_GOODBYE_LINE = "I'm not able to hear you, so I'll end this call now. Please call us back any time. Goodbye."
RECOVERY_FILLER_LINE = "One moment."
TOOL_FILLER_LINE = "Let me check that."  # said once if a lookup runs longer than limits.filler_delay_s


def direct_numbers(profile: BusinessProfile | None = None) -> dict[str, str]:
    """Numbers the caller can dial if a transfer drops, by route."""
    return (profile or default_profile()).direct_numbers()


def max_duration_line(profile: BusinessProfile | None = None) -> str:
    profile = profile or default_profile()
    route = profile.fallback_route
    if not route:
        return "I'm sorry this is taking a while. Please call us back and we will help you. Goodbye."
    target = profile.transfer_targets[route]
    line = f"I'm sorry this is taking a while. Let me connect you with {target.spoken or target.label}."
    if target.resolved_direct():
        line += f" If the call is disconnected, you can call {target.resolved_direct()}."
    return line


KEYPAD_UNKNOWN_KEY = (
    "The caller pressed a key that is not on the menu. Tell them briefly that key is not available and ask what they need. "
    "Do not call any tool."
)

_KEYPAD_RESULTS = {
    "valid": "The caller typed their phone number on the keypad and it matched a registered number. They are now verified; continue as verified. Do not read the number back.",
    "invalid": "The caller typed a phone number on the keypad but it did not match a registered number. Ask them once more for the number they use with us. Do not read digits back.",
    "invalid_final": "The caller typed a phone number on the keypad and it did not match. No attempts are left: follow the flow for a caller who could not be verified.",
    "no_attempts_left": "No phone-number attempts are left: follow the flow for a caller who could not be verified.",
}


def menu_prompt(line: str) -> str:
    """Tell the model which menu the caller is now in. The line comes from the profile, not the model."""
    if not line:
        return "The caller moved within the keypad menu. Ask what they need help with."
    return f"The caller pressed a menu key. Say this to them now, in your own voice and the caller's language, and nothing else: {line}"


def keypad_entry_result(result: str) -> str:
    return _KEYPAD_RESULTS.get(result, _KEYPAD_RESULTS["invalid"])


_REFUSED = {
    "not_verified": "The caller pressed a menu key but is not verified yet. Say you need to check their phone number first, and ask for it.",
    "target_closed": "The caller pressed a key for {team}, but that team is closed right now. Say so, say when they open (call business_hours), and offer what is still possible.",
    "already_in_progress": "",  # a transfer is already under way: say nothing
    "unknown_route": "The caller pressed a key that is not on the menu. Tell them briefly and ask what they need.",
}


def route_refused(result: str, team: str) -> str:
    """What to tell the model when a keypad press could not be turned into a transfer."""
    if result in _REFUSED:
        text = _REFUSED[result].format(team=team)
        return text + " Do not call any transfer tool." if text else ""
    return f"The transfer to {team} did not work. Apologise briefly and offer to take a message or give the direct number. Do not call any transfer tool again."


ESCALATION_NEEDS_VERIFICATION = (
    "The caller needs a person. Say you will connect them as soon as you have checked their phone number, "
    "and ask for it now. Do not transfer yet."
)
ESCALATION_CLOSED = (
    "The caller needs a person, but no one is available right now. Say so kindly, say when the business opens "
    "(call business_hours), and offer to take a message if take_message is available."
)
ESCALATION_FAILED = (
    "The caller needs a person but the transfer did not work. Apologise briefly, give the direct number "
    "from the transfer rules, and offer to take a message if take_message is available."
)


def announce_line(profile: BusinessProfile, route: str) -> str:
    """The line said before a transfer the code starts (keypad, escalation). The model's own transfers use the flow."""
    target = profile.transfer_targets[route]
    direct = target.resolved_direct()
    if target.announce:
        return _fill(target.announce, direct=direct)
    return f"One moment while I connect you to {target.spoken or target.label}."


def say_exactly(line: str) -> str:
    return f'Say exactly: "{line}" Do not call any tool.'


SAFETY_FOLLOW_UP = (
    "You have just said the emergency line. Stay calm and brief. Ask if they are safe or need anything else, "
    "do not give medical or counselling advice, and do not continue with other business until they answer."
)
