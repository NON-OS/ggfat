"""Access tokens for the app."""
from itsdangerous import BadSignature, SignatureExpired, TimedJSONWebSignatureSerializer

HOUR = 3600


class TokenError(Exception):
    """`expired` says whether the user only has to sign in again."""
    def __init__(self, text, expired=False):
        super().__init__(text)
        self.expired = expired


def make(secret, user, rights=()):
    return TimedJSONWebSignatureSerializer(secret, expires_in=HOUR).dumps({"user": user, "rights": list(rights)}).decode("ascii")


def read(secret, token):
    try:
        data, header = TimedJSONWebSignatureSerializer(secret, expires_in=HOUR).loads(token, return_header=True)
    except SignatureExpired as error:
        raise TokenError(f"signed out since {error.date_signed:%Y-%m-%d %H:%M}", expired=True) from error
    except BadSignature as error:
        raise TokenError("not a token of ours") from error
    return {"user": data["user"], "rights": data["rights"], "until": header["exp"]}
