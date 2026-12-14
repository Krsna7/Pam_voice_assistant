"""Turn a business's own documents and web pages into FAQ candidates (feature 18.44), for a person to review (19.19).

No model is involved: question-and-answer pairs are found by structure (a line ending in a question mark followed by its
answer, or a heading followed by its paragraph). Nothing goes live from here: candidates are saved as `pending`, and only an
approved candidate is added to the profile's draft. Web pages are fetched through the SSRF guard with a size cap.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
from pathlib import Path

import security

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 800_000
MAX_ANSWER_CHARS = 600


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|nav|footer|header|noscript)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<h[1-6][^>]*>", "\n\n## ", raw)
    raw = re.sub(r"(?i)</h[1-6]>", "\n", raw)
    raw = re.sub(r"(?i)<(br|/p|/div|/li|/tr)[^>]*>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(raw)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()


def extract(text: str, source: str = "") -> list[dict]:
    """Candidate FAQs from plain text or markdown. Each: id, question, answer, keywords, source, status=pending."""
    lines = [l.rstrip() for l in text.splitlines()]
    out: list[dict] = []
    i = 0

    def take_answer(start: int) -> tuple[str, int]:
        buf, j = [], start
        while j < len(lines):
            s = lines[j].strip()
            if not s:
                if buf:
                    break
                j += 1
                continue
            if s.endswith("?") or s.startswith("#"):
                break
            buf.append(re.sub(r"(?i)^(a|answer)\s*[:.\-]\s+", "", s) if not buf else s)
            j += 1
        return " ".join(buf), j

    while i < len(lines):
        s = re.sub(r"(?i)^(q|question)\s*[:.\-]\s+", "", lines[i].strip().lstrip("#*- ").strip())
        raw = lines[i].strip()
        if s.endswith("?") and 8 <= len(s) <= 160:
            ans, j = take_answer(i + 1)
            if ans:
                out.append(_cand(s, ans, source))
            i = max(j, i + 1)
        elif raw.startswith("#") and 3 <= len(s) <= 80:
            ans, j = take_answer(i + 1)
            if ans and len(ans) >= 30:
                out.append(_cand(f"What about {s.rstrip(':.').lower()}?", ans, source))
            i = max(j, i + 1)
        else:
            i += 1
    seen, uniq = set(), []
    for c in out:
        if c["id"] not in seen:
            seen.add(c["id"])
            uniq.append(c)
    return uniq


def _cand(question: str, answer: str, source: str) -> dict:
    answer = security.mask_pii(re.sub(r"\s+", " ", answer))[:MAX_ANSWER_CHARS]
    fid = re.sub(r"[^a-z0-9]+", "_", question.lower()).strip("_")[:40] or hashlib.sha1(question.encode()).hexdigest()[:8]
    words = [w for w in re.findall(r"[a-z]{4,}", (question + " " + answer).lower()) if w not in _STOP]
    keywords = [w for w, _ in sorted(((w, words.count(w)) for w in set(words)), key=lambda x: -x[1])[:6]]
    return {"id": fid, "question": question, "answer": answer, "keywords": keywords, "source": source[:120], "status": "pending"}


_STOP = set("this that with from your have will they there their about which would could should what when where into than then them also more some such only other these those been being were does done make just like very much".split())


def fetch_page(url: str, *, resolver=None, opener=None) -> str:
    """The text of a public web page. Raises security.UnsafeUrl for anything that points inward."""
    import urllib.request

    security.check_url(url, resolver=resolver)
    req = urllib.request.Request(url, headers={"User-Agent": "voice-agent-ingest/1"})
    with (opener or urllib.request.urlopen)(req, timeout=8) as resp:
        raw = resp.read(MAX_BYTES).decode("utf-8", "replace")
    return html_to_text(raw)


# ------------------------------------------------------------------ the review queue
def _path(tenant: str) -> Path:
    base = Path(os.getenv("PORTAL_DIR") or ROOT / "data" / "portal") / "ingest"
    return base / (re.sub(r"[^a-z0-9_-]", "_", tenant.lower()) + ".json")


def load(tenant: str) -> list[dict]:
    try:
        return json.loads(_path(tenant).read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        return []


def save(tenant: str, items: list[dict]) -> None:
    p = _path(tenant)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items), "utf-8")
    os.replace(tmp, p)


def add_candidates(tenant: str, cands: list[dict], existing_ids: set[str]) -> int:
    items = load(tenant)
    have = {c["id"] for c in items} | existing_ids
    new = [c for c in cands if c["id"] not in have]
    save(tenant, items + new)
    return len(new)


def review(tenant: str, cid: str, decision: str, *, edited: dict | None = None) -> dict | None:
    """approve | reject. Returns the approved FAQ entry (to add to the draft), else None."""
    items = load(tenant)
    for c in items:
        if c["id"] == cid and c["status"] == "pending":
            if decision == "approve":
                c.update({k: v for k, v in (edited or {}).items() if k in ("question", "answer", "keywords")})
                c["status"] = "approved"
                save(tenant, items)
                return {k: c[k] for k in ("id", "question", "answer", "keywords", "source")}
            c["status"] = "rejected"
            save(tenant, items)
    return None
