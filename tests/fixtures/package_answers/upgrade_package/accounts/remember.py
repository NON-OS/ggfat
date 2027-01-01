"""The cookie that keeps a user signed in. Its value is `name.time.signature`."""
import hmac

from itsdangerous import BadSignature, TimestampSigner

MONTH = 30 * 24 * 3600


def make(secret, name):
    return TimestampSigner(secret, salt="remember", key_derivation="hmac").sign(name).decode("utf-8")


def who(secret, cookie, signed_out=()):
    """The name in the cookie, or None when it does not count."""
    if any(hmac.compare_digest(cookie.encode(), old.encode()) for old in signed_out):
        return None
    try:
        return TimestampSigner(secret, salt="remember", key_derivation="hmac").unsign(cookie, max_age=MONTH).decode("utf-8")
    except BadSignature:
        return None
