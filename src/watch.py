"""What the call controller notices in the conversation, in code (Phases 3, 8 and 9).

On the caller's words: card numbers (stop, use a link, keep nothing), spoken attempts to change the rules, sensitive
topics with a scripted line, tone and long stories, robocall phrases, and a request to slow down. On the assistant's
words: promises, advice, blocked terms, competitors and prices that are not approved. Findings are counted and named,
never quoted. The model is nudged one at a time so two corrections never talk over each other.
"""
from __future__ import annotations

import asyncio
import logging
import time

import guardrails
import prompt
import security
import tone

logger = logging.getLogger("phone-assistant")

MAX_NUDGES = 6
MAX_CORRECTIONS = 3

CARD_REDIRECT = (
    "The caller is reading out a card number. Stop them politely: say you cannot take card numbers by phone and that you "
    "can text a secure payment link instead. Do not repeat any digits.")
ACCESSIBILITY_ON = "Understood, I'll slow down and keep it simple."


class Watcher:
    def __init__(self, controller) -> None:
        self.c = controller
        self._lock = asyncio.Lock()
        self._nudges = 0
        self._corrections = 0
        self._hint = ""
        self._base_instructions: str | None = None
        self._offers = None
        p = controller.profile
        if p is not None:
            self._offers = guardrails.Offers.from_profile(p)
        self._turns = 0

    @property
    def state(self):
        return self.c.state

    async def nudge(self, instructions: str, *, speak_exactly: bool = False) -> None:
        """Say or tell something decided in code, one at a time, and never while a transfer is under way."""
        if not instructions or self._nudges >= MAX_NUDGES or self.c._busy():
            return
        async with self._lock:
            if self.c._busy():
                return
            self._nudges += 1
            await (self.c._say(prompt.say_exactly(instructions)) if speak_exactly else self.c.tell_model(instructions))

    # ---------------------------------------------------------------- the caller
    def on_user(self, text: str) -> None:
        p, s = self.c.profile, self.state
        if p is None or not text:
            return
        self._turns += 1
        if security.has_card_number(text):  # 18.15, 18.41: nothing is kept, a link is offered
            if not s.sensitive_capture:
                s.sensitive_capture = True
                self._task(self.nudge(CARD_REDIRECT))
        if p.guardrails.injection_defence and guardrails.is_injection(text):  # 15.3
            s.injection_attempts += 1
            if s.injection_attempts <= 2:
                self._task(self.nudge(guardrails.INJECTION_REMINDER))
        topic = guardrails.match_topic(text, p, s.topics_said)  # 18.30
        if topic is not None:
            s.topics_said.add(topic.id)
            self._task(self.nudge(topic.disclaimer, speak_exactly=True))
        if p.spam.hang_up_on_robocall and self._turns <= 2 and security.SpamFilter.robocall_phrase(text):  # 17.14
            self._task(self._end_robocall())
            return
        found = tone.tags(text)
        if found:
            new = found - s.tone
            s.tone |= found
            if tone.SLOW in new and not s.accessibility:
                self.slow_mode()
            if new & {tone.ANGRY, tone.ANXIOUS, tone.CONFUSED, tone.RUSHED, tone.COMPLAINT, tone.THIRD_PARTY, tone.PROBING}:
                self._task(self.set_hint(tone.hint(found)))
        if tone.is_long_story(text):
            s.long_story = True
            self._task(self.set_hint(tone.hint(found) + " The caller told a long story: when they stop, say in one sentence what you understood they need, then act."))
        if s.confused_streak:
            step = tone.repair_step(s.confused_streak)
            if step:
                self._task(self.set_hint(step))  # 20.9: the repair ladder, one rung per failed turn

    def slow_mode(self) -> None:
        """The caller asked us to slow down or be simpler (12.13): more patience in the silence timers."""
        s, p = self.state, self.c.profile
        s.accessibility = True
        extra = p.accessibility.silence_extra_s if p is not None else 8.0
        self.c.silence_timeout += extra
        self.c.silence_reprompts += p.accessibility.extra_reprompts if p is not None else 1
        self._task(self.set_hint(tone.HINTS[tone.SLOW]))

    async def set_hint(self, hint: str) -> None:
        """Add a 'right now' line to the model's instructions. Replaces the last one; removes nothing else."""
        agent = getattr(self.c.session, "current_agent", None)
        update = getattr(agent, "update_instructions", None)
        if update is None or not hint:
            return
        if self._base_instructions is None:
            self._base_instructions = str(getattr(agent, "instructions", ""))
        self._hint = hint
        try:
            await update(f"{self._base_instructions}\n\nRight now with this caller: {hint}")
        except Exception as exc:
            logger.warning("[watch] could not update instructions: %s", type(exc).__name__)

    async def _end_robocall(self) -> None:
        if self.c._busy():
            return
        logger.info("[watch] robocall phrase heard, ending the call")
        self.state.end_reason = "robocall"
        self.c._ending = True
        await self.c.hang_up("robocall")

    # ---------------------------------------------------------------- the assistant
    def on_item(self, ev) -> None:
        item = getattr(ev, "item", None)
        if getattr(item, "role", None) != "assistant" or self.c.profile is None:
            return
        text = getattr(item, "text_content", None)
        if text is None:
            text = " ".join(str(x) for x in (getattr(item, "content", None) or []) if isinstance(x, str))
        found = guardrails.check_output(text, self.c.profile, self._offers)
        if not found:
            return
        self.state.guardrail_flags.extend(found)
        logger.warning("[guardrails] flagged: %s", ",".join(found))  # names only, never the words
        if self._corrections < MAX_CORRECTIONS:
            self._corrections += 1
            self._task(self.nudge(guardrails.correction_prompt(found, self.c.profile)))

    def _task(self, coro) -> None:
        try:
            asyncio.get_running_loop().create_task(coro)
        except RuntimeError:  # no running loop (a synchronous test): close the coroutine quietly
            coro.close()
