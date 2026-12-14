"""Single sign-on with OpenID Connect ID tokens (feature 10.4): RS256 and HS256, checked in code.

`verify_id_token` checks the signature against the identity provider's published keys (JWKS), the issuer, the audience
and the expiry, and returns the claims. `map_claims` turns the claims into a role and tenant using the business's own
mapping (email domain, or a group claim). Anything unmapped gets the read-only role. Tested with generated keys; not yet run
against Okta, Entra ID or Google.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time


class SsoError(Exception):
    pass


def _b64d(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def verify_id_token(token: str, *, jwks: dict | None = None, secret: str = "", issuer: str, audience: str, now: float | None = None,
                    leeway_s: int = 60) -> dict:
    try:
        head_b, body_b, sig_b = token.split(".")
        header, claims = json.loads(_b64d(head_b)), json.loads(_b64d(body_b))
    except Exception as exc:
        raise SsoError("malformed token") from exc
    alg, signed, sig = header.get("alg"), f"{head_b}.{body_b}".encode(), _b64d(sig_b)
    if alg == "RS256":
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa

        key = next((k for k in (jwks or {}).get("keys", []) if k.get("kid") == header.get("kid") and k.get("kty") == "RSA"), None)
        if key is None:
            raise SsoError("unknown signing key")
        pub = rsa.RSAPublicNumbers(int.from_bytes(_b64d(key["e"]), "big"), int.from_bytes(_b64d(key["n"]), "big")).public_key()
        try:
            pub.verify(sig, signed, padding.PKCS1v15(), hashes.SHA256())
        except InvalidSignature as exc:
            raise SsoError("bad signature") from exc
    elif alg == "HS256":
        if not secret or not hmac.compare_digest(hmac.new(secret.encode(), signed, hashlib.sha256).digest(), sig):
            raise SsoError("bad signature")
    else:  # "none" and everything else is refused
        raise SsoError("unsupported algorithm")
    t = now if now is not None else time.time()
    if claims.get("iss") != issuer:
        raise SsoError("wrong issuer")
    aud = claims.get("aud")
    if audience not in (aud if isinstance(aud, list) else [aud]):
        raise SsoError("wrong audience")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] + leeway_s < t:
        raise SsoError("token expired")
    if not claims.get("sub"):
        raise SsoError("no subject")
    return claims


def map_claims(claims: dict, mapping: dict) -> tuple[str, str]:
    """(role, tenant). mapping: {"domains": {"acme.com": {"tenant": "acme", "role": "manager"}}, "groups": {"voice-admins": {...}}}."""
    email = str(claims.get("email", "")).lower()
    if claims.get("email_verified") is False:
        return "read_only", ""
    for g in claims.get("groups", []) or []:
        m = (mapping.get("groups") or {}).get(g)
        if m:
            return m.get("role", "read_only"), m.get("tenant", "")
    m = (mapping.get("domains") or {}).get(email.rsplit("@", 1)[-1]) if "@" in email else None
    return (m.get("role", "read_only"), m.get("tenant", "")) if m else ("read_only", "")


def make_hs256(claims: dict, secret: str) -> str:
    """For tests and local development only."""
    head = _b64e(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64e(json.dumps(claims).encode())
    sig = _b64e(hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"
