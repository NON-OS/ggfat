"""Invitations to a team. They do not run out; a team keeps a list of the ones it took back."""
from itsdangerous import BadData

from . import jws
from .tokens import TokenError


def make(secret, team, mail):
    return jws.make(secret, "invite", "HS256", {"team": team, "mail": mail}, {"kid": "2019"})


def read(secret, invite, taken_back=()):
    try:
        _, data = jws.read(secret, "invite", "HS256", invite)
    except BadData as error:
        raise TokenError("not an invitation of ours") from error
    if invite in taken_back:
        raise TokenError("this invitation was taken back")
    return data["team"], data["mail"]
