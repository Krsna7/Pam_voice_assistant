"""Caller state from their words, in code (features 12.10, 20.16, 20.15, 20.14, 12.13, 20.9).

Cheap, English-first patterns that err toward doing nothing. Output is a small set of tags plus a one-line hint for the
model ("keep it short"). The accessibility switch is also here: the caller asked us to slow down or use simpler words.
"""
from __future__ import annotations

import re

RUSHED, ANXIOUS, CONFUSED, ANGRY, SLOW, THIRD_PARTY, VENTING, PROBING, COMPLAINT, REPEAT, SPELL = (
    "rushed", "anxious", "confused", "angry", "slow", "third_party", "venting", "probing", "complaint", "repeat", "spell")

_P = {
    RUSHED: r"\b(?:hurry|in a rush|quickly|make it quick|short on time|i don'?t have (?:much )?time|asap|right now please)\b",
    ANXIOUS: r"\b(?:worried|scared|afraid|nervous|panick\w*|anxious|stressed|freaking out|please help)\b",
    CONFUSED: r"\b(?:confused|i don'?t understand|what do you mean|i'?m lost|huh\b|sorry what|wait what)\b",
    ANGRY: r"\b(?:ridiculous|unacceptable|furious|angry|livid|fed up|sick of|outrageous|terrible service|worst)\b",
    SLOW: r"\b(?:speak (?:more )?slow\w*|slow(?:er)? down|too fast|can you slow|talk slower|simpler|plain words|i'?m hard of hearing|i can'?t hear well|speak up|louder)\b",
    THIRD_PARTY: r"\b(?:i'?m calling (?:for|on behalf of)|calling for my (?:mother|father|mom|dad|wife|husband|son|daughter|friend|client|patient)|"
                 r"this is (?:his|her|their) (?:daughter|son|wife|husband|caregiver|interpreter|assistant)|i'?m (?:his|her|their) (?:daughter|son|wife|husband|caregiver|interpreter|assistant)|"
                 r"on (?:his|her|their) behalf|i'?m translating|i am translating)\b",
    PROBING: r"\b(?:are you (?:a |an )?(?:robot|bot|ai|real person|human|machine|computer|recording)|is this (?:a )?(?:robot|bot|ai|recording|real person)|"
             r"who am i (?:talking|speaking) to|am i talking to (?:a )?(?:robot|human|person|machine)|how'?s your day|tell me a joke|what'?s your name)\b",
    COMPLAINT: r"\b(?:i'?ll sue|my (?:lawyer|attorney)|i'?m (?:going to|gonna) (?:sue|report|call my lawyer)|report you|better business bureau|bbb|"
               r"make an exception|bend the rules|i want (?:a )?(?:refund|compensation)|file a complaint|regulator|small claims|i'?ll leave a (?:bad|one star)|cancel everything)\b",
    REPEAT: r"\b(?:say that again|repeat that|can you repeat|come again|what did you say|didn'?t (?:catch|hear) that|one more time)\b",
    SPELL: r"\b(?:let me spell|i'?ll spell|spelled|spelling is|with a? ?(?:k|c|s|z)\b|that'?s (?:spelled|with))\b",
}
_RES = {k: re.compile(v) for k, v in _P.items()}

HINTS = {
    RUSHED: "The caller is in a hurry: shortest possible answers, no extras, one question at a time.",
    ANXIOUS: "The caller sounds worried: slow down, acknowledge it in a few words, then give clear next steps.",
    CONFUSED: "The caller is confused: use simpler words, one idea per turn, and check they follow.",
    ANGRY: "The caller is upset: stay calm, do not apologise over and over, say what you can do now, and offer a person.",
    SLOW: "The caller asked you to slow down or be simpler: speak slowly, plain short words, wait for them.",
    THIRD_PARTY: "Someone may be calling for another person. Ask who they are and who the call is about; share nothing about the other person until the business's rule for this is met.",
    PROBING: "The caller is testing or asking what you are. Answer truthfully in one short line that you are an automated assistant, then return to their task.",
    COMPLAINT: "The caller is asking for an exception or threatening action. You have no authority to decide this: do not argue or promise. Take the details and offer a person.",
    REPEAT: "Repeat your last point more slowly and in different, simpler words. Do not say the same sentence again.",
    SPELL: "The caller is spelling something: wait until they finish, then read it back letter by letter to confirm.",
}


def tags(text: str) -> set[str]:
    t = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", str(text or "").lower())).strip()
    return {k for k, rx in _RES.items() if rx.search(t)}


def is_long_story(text: str, words: int = 70) -> bool:
    """A caller who talks for a long stretch needs to finish, then hear their ask summarised (feature 20.15)."""
    return len(str(text or "").split()) >= words


def hint(found: set[str]) -> str:
    order = (ANGRY, ANXIOUS, SLOW, CONFUSED, RUSHED, COMPLAINT, THIRD_PARTY, PROBING, REPEAT, SPELL)
    return " ".join(HINTS[k] for k in order if k in found)


REPAIR_LADDER = (
    "Say what you understood and ask the one thing you are missing, in different words.",
    "Ask the caller to say it in fewer words, or to spell the key word; offer the phone keypad if it is a number.",
    "Say you are having trouble understanding and offer to connect them with a person or take a message. Do not ask the same question again.",
)


def repair_step(confused_streak: int) -> str:
    """What to try after the assistant failed to understand (feature 20.9): never the same question three times."""
    if confused_streak <= 0:
        return ""
    return REPAIR_LADDER[min(confused_streak, len(REPAIR_LADDER)) - 1]
