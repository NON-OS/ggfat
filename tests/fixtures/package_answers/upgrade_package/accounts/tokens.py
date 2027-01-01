"""Access tokens for the app."""
import time
from datetime import UTC, datetime

from itsdangerous import BadData

from . import jws

HOUR = 3600


class TokenError(Exception):
    """`expired` says whether the user only has to sign in again."""
    def __init__(self, text, expired=False):
        super().__init__(text)
        self.expired = expired


def make(secret, user, rights=()):
    now = int(time.time())
    return jws.make(secret, None, "HS512", {"user": user, "rights": list(rights)}, {"iat": now, "exp": now + HOUR})


def read(secret, token):
    try:
        header, data = jws.read(secret, None, "HS512", token)
        until = int(header["exp"])
        if until < 0:
            raise ValueError("a time before 1970")
    except (BadData, KeyError, ValueError) as error:
        raise TokenError("not a token of ours") from error
    if until < int(time.time()):
        raise TokenError(f"signed out since {datetime.fromtimestamp(header['iat'], UTC):%Y-%m-%d %H:%M}", expired=True)
    return {"user": data["user"], "rights": data["rights"], "until": until}
