"""Decide in code when the caller needs a person (features 14.4, 17.13).

Reads what the caller said and flags four things: they asked for a person, they are angry, they are
confused by the assistant, or they used a phrase the business marks as sensitive. It errs toward doing
nothing: patterns are short and specific, and English only for now (the other languages come with their packs).
"""
from __future__ import annotations

import re
import unicodedata

HUMAN_REQUEST = "human_request"
ANGER = "anger"
CONFUSION = "confusion"
SENSITIVE = "sensitive"
CRISIS = "crisis"  # danger to life: self-harm, violence or abuse, a medical emergency (feature 20.17)

_PEOPLE = r"(?:person|human|representative|rep|manager|supervisor|operator)"
_HUMAN_RE = re.compile(
    rf"\b(?:(?:talk|speak|get|connect|transfer|put)(?: me)?(?: to| with| through to)?(?: a| an| the)?"
    rf"(?: real| live| actual)? {_PEOPLE}|(?:real|live|actual) (?:person|human)|"
    rf"i (?:want|need) (?:a|an|the)(?: real| live)? {_PEOPLE}|(?:a|an) {_PEOPLE} please)\b"
)
_BARE_RE = re.compile(rf"^(?:{_PEOPLE}|agent)$")
_ANGER_RE = re.compile(
    r"\b(?:ridiculous|useless|unacceptable|pathetic|stupid|idiot|worst|terrible|fed up|sick of|"
    r"waste of (?:my )?time|not helping|bullshit|crap|damn|f+u+c+k\w*|shit\w*)\b"
)
_CONFUSED_RE = re.compile(
    r"\b(?:i don'?t understand|what do you mean|that'?s not what i (?:asked|said|meant)|not what i asked|"
    r"you'?re not (?:listening|understanding)|you didn'?t (?:understand|listen)|that makes no sense|no no+)\b"
)


_CRISIS_RE = re.compile(
    r"\b(?:kill(?:ing)? myself|suicid\w*|end(?:ing)? my (?:own )?life|want to die|wanna die|don'?t want to (?:live|be alive)|"
    r"hurt(?:ing)? myself|harm(?:ing)? myself|going to hurt (?:him|her|them|someone|somebody|my)|"
    r"(?:is|are|keeps?|keep) (?:hitting|beating|abusing|hurting) (?:me|my)|being (?:abused|beaten)|i'?m being hurt|"
    r"(?:i )?can'?t breathe|not breathing|stopped breathing|chest pain|having (?:a |an )?(?:heart attack|stroke|seizure)|overdos\w*|"
    r"unconscious|unresponsive|choking|allergic reaction and)\b"
)


# Spanish and French, short and specific. These are a first pass and need a native speaker's review before a launch
# in that language (feature 17.27); the regression phrases are in evals/languages/.
_HUMAN_OTHER_RE = re.compile(
    r"\b(?:quiero (?:hablar con )?(?:una|un) (?:persona|humano|agente|representante|supervisor|gerente)|(?:hablar|pasame|pasarme|comunicame) con (?:una|un) (?:persona|humano|agente|representante|supervisor|gerente)|"
    r"una persona real|un humano|un agente por favor|"
    r"je veux (?:parler a|un) (?:une? )?(?:personne|humain|agent|conseiller|responsable)|(?:parler|passer) (?:a|avec)|passez moi (?:une? )?(?:personne|humain|agent|conseiller|responsable)|(?:parler|passer) (?:a|avec) (?:une? )?(?:personne|humain|agent|conseiller|responsable)|une vraie personne)\b")
_ANGER_OTHER_RE = re.compile(r"\b(?:ridiculo|inaceptable|pesimo|estoy harto|harta|pierdo mi tiempo|no sirve para nada|c'est inadmissible|scandaleux|j'en ai marre|nul|vous ne m'ecoutez pas|une honte)\b")
_CRISIS_OTHER_RE = re.compile(
    r"\b(?:quiero morir|quiero matarme|me quiero matar|suicid\w*|no quiero vivir|hacerme dano|no puedo respirar|dolor en el pecho|ataque al corazon|sobredosis|"
    r"je veux mourir|je veux me tuer|suicid\w*|je ne veux plus vivre|me faire du mal|je ne peux pas respirer|douleur (?:dans|a) la poitrine|crise cardiaque|overdose)\b")


def _norm(text: str) -> str:
    """Lower case, accents folded (so "está" matches "esta"), anything else but letters and apostrophes dropped."""
    folded = "".join(c for c in unicodedata.normalize("NFKD", str(text or "").lower()) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z' ]", " ", folded)).strip()


def classify(text: str, sensitive_terms=()) -> set[str]:
    words = _norm(text)
    if not words:
        return set()
    flags = set()
    if _HUMAN_RE.search(words) or _BARE_RE.match(words) or _HUMAN_OTHER_RE.search(words):
        flags.add(HUMAN_REQUEST)
    if _ANGER_RE.search(words) or _ANGER_OTHER_RE.search(words):
        flags.add(ANGER)
    if _CONFUSED_RE.search(words):
        flags.add(CONFUSION)
    if _CRISIS_RE.search(words) or _CRISIS_OTHER_RE.search(words):
        flags.add(CRISIS)
    padded = f" {words} "
    if any(f" {_norm(t)} " in padded for t in sensitive_terms if _norm(t)):
        flags.add(SENSITIVE)
    return flags


def decide(flags: set[str], confused_streak: int, rules) -> str:
    """The reason to escalate now, or "" to carry on. `rules` is the profile's Escalation."""
    if SENSITIVE in flags:
        return "sensitive"
    if HUMAN_REQUEST in flags and rules.on_human_request:
        return "requested"
    if ANGER in flags and rules.on_anger:
        return "frustrated"
    if rules.confused_limit and confused_streak >= rules.confused_limit:
        return "failed_twice"
    return ""
