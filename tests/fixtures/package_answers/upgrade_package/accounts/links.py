"""Links to set a new password."""
from datetime import UTC, datetime

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .tokens import TokenError

DAY = 24 * 3600


def make(secret, mail):
    return "https://example.org/reset/" + URLSafeTimedSerializer(secret, salt="reset").dumps(mail)


def read(secret, link):
    """The mail address, and for how many more minutes the link works."""
    try:
        mail, made = URLSafeTimedSerializer(secret, salt="reset").loads(link.rsplit("/", 1)[1], max_age=DAY, return_timestamp=True)
    except SignatureExpired as error:
        raise TokenError("this link is too old", expired=True) from error
    except BadSignature as error:
        raise TokenError("not a link of ours") from error
    return mail, int(DAY - (datetime.now(UTC) - made).total_seconds()) // 60
