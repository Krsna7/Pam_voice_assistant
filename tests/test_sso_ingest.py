import base64
import json
import time

import pytest

import ingest
import security
import sso

SECRET = "unit-test-secret-unit-test-secret"
CLAIMS = {"sub": "u1", "iss": "https://idp.example", "aud": "portal", "email": "a@acme.example", "email_verified": True}


def tok(**over):
    return sso.make_hs256({**CLAIMS, "exp": time.time() + 600, **over}, SECRET)


def verify(t, **kw):
    return sso.verify_id_token(t, secret=SECRET, issuer="https://idp.example", audience="portal", **kw)


def test_hs256_ok_and_rejections():
    assert verify(tok())["sub"] == "u1"
    for bad, why in [(tok(exp=time.time() - 3600), "expired"), (tok(aud="other"), "audience"), (tok(iss="https://evil.example"), "issuer"),
                     (tok(sub=""), "subject")]:
        with pytest.raises(sso.SsoError, match=why):
            verify(bad)
    with pytest.raises(sso.SsoError, match="signature"):
        sso.verify_id_token(tok(), secret="another-secret", issuer="https://idp.example", audience="portal")
    with pytest.raises(sso.SsoError):
        sso.verify_id_token(tok(), secret="", issuer="https://idp.example", audience="portal")  # no secret set: HS256 is off
    with pytest.raises(sso.SsoError, match="malformed"):
        verify("not.a.jwt.at.all")
    assert verify(tok(aud=["x", "portal"]))["aud"] == ["x", "portal"]
    assert verify(tok(exp=time.time() - 30))  # inside the leeway


def test_alg_none_and_unknown_algs_refused():
    e = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    for alg in ("none", "HS512", "ES256"):
        t = f"{e({'alg': alg})}.{e({**CLAIMS, 'exp': time.time() + 600})}."
        with pytest.raises(sso.SsoError, match="unsupported"):
            verify(t)


def _rsa():
    pytest.importorskip("cryptography")
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nums = key.public_key().public_numbers()
    b = lambda n: base64.urlsafe_b64encode(n.to_bytes((n.bit_length() + 7) // 8, "big")).decode().rstrip("=")
    jwks = {"keys": [{"kty": "RSA", "kid": "k1", "n": b(nums.n), "e": b(nums.e)}]}

    def sign(claims, kid="k1"):
        e = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
        head, body = e({"alg": "RS256", "kid": kid}), e(claims)
        sig = key.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{head}.{body}.{base64.urlsafe_b64encode(sig).decode().rstrip('=')}"

    return jwks, sign


def test_rs256_with_jwks():
    jwks, sign = _rsa()
    good = sign({**CLAIMS, "exp": time.time() + 600})
    assert sso.verify_id_token(good, jwks=jwks, issuer="https://idp.example", audience="portal")["sub"] == "u1"
    with pytest.raises(sso.SsoError, match="unknown signing key"):
        sso.verify_id_token(sign({**CLAIMS, "exp": time.time() + 600}, kid="other"), jwks=jwks, issuer="https://idp.example", audience="portal")
    h, b, s = good.split(".")
    forged = base64.urlsafe_b64encode(json.dumps({**CLAIMS, "exp": time.time() + 600, "email": "boss@acme.example"}).encode()).decode().rstrip("=")
    with pytest.raises(sso.SsoError, match="signature"):
        sso.verify_id_token(f"{h}.{forged}.{s}", jwks=jwks, issuer="https://idp.example", audience="portal")
    other, _ = _rsa()
    with pytest.raises(sso.SsoError, match="signature"):
        sso.verify_id_token(good, jwks=other, issuer="https://idp.example", audience="portal")  # same kid, different key


def test_map_claims():
    m = {"domains": {"acme.example": {"tenant": "acme", "role": "manager"}}, "groups": {"admins": {"tenant": "acme", "role": "owner"}}}
    assert sso.map_claims({"email": "a@acme.example"}, m) == ("manager", "acme")
    assert sso.map_claims({"email": "a@acme.example", "groups": ["admins"]}, m) == ("owner", "acme")
    assert sso.map_claims({"email": "a@other.example"}, m) == ("read_only", "")
    assert sso.map_claims({"email": "a@acme.example", "email_verified": False}, m) == ("read_only", "")  # unverified email never maps
    assert sso.map_claims({}, {}) == ("read_only", "")


# ---------------------------------------------------------------- ingest
PAGE = """<html><head><script>var x=1;</script><style>p{}</style></head><body><nav>Home Contact</nav>
<h2>Do you accept insurance?</h2><p>We accept most major plans. Call us with your member card handy.</p>
<h2>Parking</h2><p>Free parking is available behind the building for all patients and visitors, up to two hours.</p>
<p>Call 555-123-4567 or write jo@example.com. Card 4111 1111 1111 1111.</p><footer>Copyright</footer></body></html>"""


def test_html_to_text_drops_scripts_and_nav():
    t = ingest.html_to_text(PAGE)
    assert "var x" not in t and "Home Contact" not in t and "Copyright" not in t and "## Do you accept insurance?" in t


def test_extract_candidates_and_masking():
    c = ingest.extract(ingest.html_to_text(PAGE), "https://example.com/faq")
    qs = {x["question"] for x in c}
    assert "Do you accept insurance?" in qs and any("parking" in q.lower() for q in qs)
    blob = json.dumps(c)
    assert "4111" not in blob and "jo@example.com" not in blob  # PII is masked before a person reviews it
    assert all(x["status"] == "pending" and x["source"] == "https://example.com/faq" for x in c)
    qa = ingest.extract("Q: Do you take walk-ins?\nA: Yes, on weekday mornings.")
    assert qa[0]["question"] == "Do you take walk-ins?" and qa[0]["answer"] == "Yes, on weekday mornings."


def test_review_queue(tmp_path, monkeypatch):
    monkeypatch.setenv("PORTAL_DIR", str(tmp_path))
    c = ingest.extract("Q: Do you take walk-ins?\nA: Yes, on weekday mornings.\n\nQ: Is there parking?\nA: Free behind the building.")
    assert ingest.add_candidates("t1", c, set()) == 2
    assert ingest.add_candidates("t1", c, set()) == 0  # no duplicates
    assert ingest.add_candidates("t1", c, {c[0]["id"]}) == 0
    assert ingest.review("t1", c[0]["id"], "reject") is None
    got = ingest.review("t1", c[1]["id"], "approve", edited={"answer": "Yes, free."})
    assert got["answer"] == "Yes, free." and set(got) == {"id", "question", "answer", "keywords", "source"}
    assert ingest.review("t1", c[1]["id"], "approve") is None  # already decided
    assert {x["status"] for x in ingest.load("t1")} == {"rejected", "approved"}
    assert ingest.load("t2") == []


def test_fetch_page_blocks_internal_addresses():
    for url in ("http://127.0.0.1/", "http://localhost/x", "http://169.254.169.254/latest/meta-data", "http://10.0.0.5/", "file:///etc/passwd"):
        with pytest.raises(security.UnsafeUrl):
            ingest.fetch_page(url)

    class R:
        def __init__(self, b): self.b = b
        def read(self, n): return self.b[:n]
        def __enter__(self): return self
        def __exit__(self, *a): return False

    out = ingest.fetch_page("https://example.com/faq", resolver=lambda h: ["93.184.216.34"], opener=lambda req, timeout: R(PAGE.encode()))
    assert "Parking" in out
