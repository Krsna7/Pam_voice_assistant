"""Prompt quality lint (feature 20.23): catches the mistakes that make a voice assistant behave badly.

Checks the rendered instructions for one profile: collisions (the same action told to always and never happen), tools the
prompt names that the agent does not have, tools the agent has that the prompt never explains, a missing statement of
what a good call looks like, too many fixed scripts, repeated sentences, and a prompt that is simply too long.
Findings are `error` (fix before launch) or `warn`. Run through scripts/lint_prompt.py or the test suite.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_WORDS = 3200
MAX_FIXED_LINES = 14
SUCCESS_RE = re.compile(r"(?:goal|success|a good call|the aim|your job is)", re.I)


@dataclass
class Finding:
    level: str  # error | warn
    code: str
    text: str


def _lines(text: str) -> list[str]:
    return [l.strip(" -*\t") for l in text.splitlines() if l.strip()]


def lint(instructions: str, tool_names: set[str], profile=None) -> list[Finding]:
    out: list[Finding] = []
    words = len(instructions.split())
    if words > MAX_WORDS:
        out.append(Finding("warn", "too_long", f"The prompt is {words} words (over {MAX_WORDS}). Long prompts cost latency and bury rules."))
    lines = _lines(instructions)

    # collisions: "always X" and "never X" on the same verb phrase
    always = {m.group(1).strip().lower() for l in lines for m in re.finditer(r"\balways ([a-z ]{4,30})", l, re.I)}
    never = {m.group(1).strip().lower() for l in lines for m in re.finditer(r"\bnever ([a-z ]{4,30})", l, re.I)}
    for a in always:
        for n in never:
            if a.split()[0] == n.split()[0] and a.split()[0] not in ("be", "say", "use", "the") and len(a.split()[0]) > 3:
                out.append(Finding("warn", "collision", f"One line says always \"{a}\", another says never \"{n}\"."))
    # tools named in the prompt vs tools the agent has
    named = set(re.findall(r"\b([a-z]+(?:_[a-z]+)+)\(", instructions)) | {t for t in tool_names if re.search(rf"\b{t}\(", instructions)}
    for t in sorted(named - tool_names):
        out.append(Finding("error", "unknown_tool", f"The prompt tells the model to call {t}(), which this agent does not have."))
    for t in sorted(tool_names - named):
        if t not in ("transfer_to_pts", "transfer_to_tso", "transfer_to_billing"):
            out.append(Finding("warn", "unexplained_tool", f"The agent has the tool {t} but the prompt never says when to use it (one tool, one job, one line)."))
    if not SUCCESS_RE.search(instructions) and profile is not None and not profile.flow:
        out.append(Finding("warn", "no_success_criteria", "No statement of what a good call is. Add one line: the goal, and what 'done' means."))
    fixed = [l for l in lines if re.search(r"[\"“][^\"”]{25,}[\"”]", l)]
    if len(fixed) > MAX_FIXED_LINES:
        out.append(Finding("warn", "too_many_fixed_scripts", f"{len(fixed)} lines are word-for-word scripts. The model sounds robotic when most of the call is scripted."))
    seen: dict[str, int] = {}
    for l in lines:
        k = re.sub(r"\W+", " ", l.lower()).strip()
        if len(k) > 40:
            seen[k] = seen.get(k, 0) + 1
    for k, n in seen.items():
        if n > 1:
            out.append(Finding("warn", "repeated_line", f"A line appears {n} times: \"{k[:60]}...\""))
    if re.search(r"\b(ignore|disregard)\b[^.\n]{0,40}\b(above|previous|earlier) (instructions|rules)", instructions, re.I):
        out.append(Finding("error", "self_injection", "The prompt itself contains an instruction-override phrase."))
    return out
