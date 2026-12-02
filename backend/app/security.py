"""Password and browser request protection. No credentials are logged."""
import base64
import hashlib
import hmac
import secrets
from urllib.parse import urlsplit


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    value = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(value).decode()


def verify_password(password: str, encoded: str) -> bool:
    try:
        kind, salt, expected = encoded.split("$")
        if kind != "scrypt":
            return False
        value = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt, validate=True), n=16384, r=8, p=1)
        return hmac.compare_digest(value, base64.b64decode(expected, validate=True))
    except (ValueError, TypeError):
        return False


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def csrf_for(session_token: str, secret: str) -> str:
    return hmac.new(secret.encode(), ("csrf:" + session_token).encode(), hashlib.sha256).hexdigest()


def valid_origin(origin: str | None, configured: str) -> bool:
    if not origin:
        return False
    candidate, allowed = urlsplit(origin), urlsplit(configured)
    return (candidate.scheme in ("http", "https") and candidate.scheme == allowed.scheme
            and candidate.netloc == allowed.netloc and candidate.path in ("", "/")
            and not candidate.query and not candidate.fragment and candidate.username is None)
