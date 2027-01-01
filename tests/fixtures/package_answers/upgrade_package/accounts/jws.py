"""The signed tokens of itsdangerous 1.1, which 2.1 took out: header.data.signature, signed with a key made from
the secret and the salt, or with the secret itself when there is no salt."""
import hashlib
import json

from itsdangerous import BadData, BadPayload, BadSignature, HMACAlgorithm, Signer, base64_decode, base64_encode

DIGESTS = {"HS256": hashlib.sha256, "HS512": hashlib.sha512}


def _signer(secret, salt, name):
    return Signer(secret, salt=salt, key_derivation="django-concat" if salt else "none", algorithm=HMACAlgorithm(DIGESTS[name]))


def make(secret, salt, name, data, header=None):
    parts = ({"alg": name, **(header or {})}, data)
    body = b".".join(base64_encode(json.dumps(part, separators=(",", ":"))) for part in parts)
    return _signer(secret, salt, name).sign(body).decode("ascii")


def read(secret, salt, name, token):
    """Header and data. BadData when the token is not one of ours."""
    try:
        body = _signer(secret, salt, name).unsign(token)
        header, data = (json.loads(base64_decode(part)) for part in body.split(b"."))
    except BadData:
        raise
    except ValueError as error:
        raise BadPayload("cannot be read", original_error=error) from error
    if not isinstance(header, dict) or header.get("alg") != name:
        raise BadSignature("another algorithm")
    return header, data
