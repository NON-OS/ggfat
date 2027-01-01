"""Invitations to a team. They do not run out; a team keeps a list of the ones it took back."""
from itsdangerous import BadData, JSONWebSignatureSerializer

from .tokens import TokenError


def _signer(secret):
    return JSONWebSignatureSerializer(secret, salt="invite", algorithm_name="HS256")


def make(secret, team, mail):
    return _signer(secret).dumps({"team": team, "mail": mail}, header_fields={"kid": "2019"}).decode("ascii")


def read(secret, invite, taken_back=()):
    try:
        data = _signer(secret).loads(invite)
    except BadData as error:
        raise TokenError("not an invitation of ours") from error
    if invite in taken_back:
        raise TokenError("this invitation was taken back")
    return data["team"], data["mail"]
