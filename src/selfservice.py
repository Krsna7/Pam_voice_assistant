"""Self-service engines (Phase 6): read-only lookups and branching troubleshooting scripts.

* 11.1, 11.3, 11.7, 18.13: `lookup_action` reads an order, bill, outage or ticket through the Lookup connector. The
  profile says which fields may be spoken; text in the record is cleaned so it cannot carry instructions; a sensitive
  lookup waits for the caller's OK to talk about it now (20.21).
* 11.2, 18.43: `ScriptRun` walks a profile's troubleshooting script. Code picks each next step from the caller's
  answer; the model only says it. Anything not understood twice goes to a person.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import actions
import guardrails
from connectors.base import ConnectorError

_YES = re.compile(r"\b(?:yes|yeah|yep|yup|sure|it is|it does|i do|done|did|ok|okay|working|fixed|solid|green|on)\b")
_NO = re.compile(r"\b(?:no|nope|nah|not|isn'?t|doesn'?t|didn'?t|still|off|red|blinking|flashing)\b")
SYNONYMS = {"yes": _YES, "no": _NO}


# ------------------------------------------------------------------ lookups
def _clean(value):
    return guardrails.clean_tool_text(value) if isinstance(value, str) else value


def lookup_action(profile) -> actions.ActionSpec | None:
    if not profile.lookups:
        return None
    by_id = {l.id: l for l in profile.lookups}

    async def handler(args, env):
        spec = by_id.get(str(args.get("kind", "")).lower())
        if spec is None:
            raise actions.Declined("unknown_lookup", "say what you can look up")
        if spec.sensitive and not getattr(env.state, "privacy_ok", False):
            return {"say": "privacy_check: ask the caller if it is OK to talk about this now, then call privacy_ok"}
        record = await env.connectors.lookup.get(spec.id, str(args.get("ref", "")).strip())
        if not record:
            return {"found": False, "say": "not_found: ask them to check the number and try once more, or offer a person"}
        if spec.say:
            record = {k: v for k, v in record.items() if k in spec.say}
        record = {k: _clean(v) for k, v in record.items()}
        bal = record.get("balance") or record.get("amount_due")
        if bal is not None:
            env.state.payable = _amount(bal)  # the only amount a payment link may be for (feature 15.4)
        return {"found": True, **record}

    return actions.ActionSpec("lookup_record", "read", handler, verify="caller_id" if any(l.verified_only for l in profile.lookups) else "none",
                              retries=1, connector="lookup")


def _amount(value) -> float | None:
    try:
        return round(float(re.sub(r"[^\d.]", "", str(value))), 2)
    except ValueError:
        return None


# ------------------------------------------------------------------ troubleshooting scripts
@dataclass
class ScriptRun:
    script: object
    step: str = ""
    unclear: int = 0
    trail: list = field(default_factory=list)
    outcome: str = ""  # "" | resolved | escalate

    def __post_init__(self):
        self.step = self.step or self.script.start

    def current(self):
        return next(s for s in self.script.steps if s.id == self.step)


def start_script(script) -> tuple[ScriptRun, str]:
    run = ScriptRun(script)
    return run, run.current().say


def advance(run: ScriptRun, answer: str) -> tuple[str, str, str]:
    """(status, say, route). status: say | unclear | resolved | escalate."""
    step = run.current()
    if step.end:
        run.outcome = step.end
        return step.end, step.say, step.route
    low = re.sub(r"[^a-z0-9' ]", " ", str(answer or "").lower())
    nxt = ""
    for key, target in step.options.items():
        pattern = SYNONYMS.get(key.lower())
        if (pattern and pattern.search(low) and not (key.lower() == "yes" and _NO.search(low))) or re.search(rf"\b{re.escape(key.lower())}\b", low):
            nxt = target
            break
    if not nxt and step.next and not step.options:
        nxt = step.next
    if not nxt:
        run.unclear += 1
        if run.unclear >= 2:
            run.outcome = "escalate"
            return "escalate", "", ""
        return "unclear", step.say, ""
    run.unclear = 0
    run.trail.append(step.id)
    run.step = nxt
    new = run.current()
    if new.end:
        run.outcome = new.end
        return new.end, new.say, new.route
    return "say", new.say, ""
