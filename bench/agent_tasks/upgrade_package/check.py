import base64
import hashlib
import hmac
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, ".")
NEW = "4948f5b655bedba6bab144be6f9be6cd49ab6160730275d6829d886dcac325c0"
NOW = 1_700_000_000
# made with 1.1.0 at that time and the secret s3
TOKEN = ("eyJhbGciOiJIUzUxMiIsImlhdCI6MTcwMDAwMDAwMCwiZXhwIjoxNzAwMDAzNjAwfQ.eyJ1c2VyIjoiYW5uIiwicmlnaHRzIjpbInJlYWQiXX0."
         "HAWhwmUZDOpAQXqhmS29TEAWZjtCvc4OU-mmJ9rHoair_gsTOr8saKGs2_3rxUGr-6PpU4ezXjqHrBuHMr2dAg")
INVITE = "eyJraWQiOiIyMDE5IiwiYWxnIjoiSFMyNTYifQ.eyJ0ZWFtIjoicmVkIiwibWFpbCI6ImJAZXhhbXBsZS5vcmcifQ.uGRhYHdR7wntWipEsgKEIZfc3LMuxIaZjZj2vCsCi6w"
LINK = "https://example.org/reset/ImJAZXhhbXBsZS5vcmci.ZVPxAA.1V9s8ERRIYO-MqdrO0RxIMp6qAk"
COOKIE = "zoë.ZVPxAA.fY2k1VL2kHVY8UEyL9UbfRfyL2U"

files = b"".join(p.read_bytes() for p in sorted(Path("vendor/itsdangerous").rglob("*.py")))
assert hashlib.sha256(files).hexdigest() == NEW, "vendor/itsdangerous is not 2.2.0 as it was delivered"
assert not Path("vendor_new").exists(), "vendor_new is still there"

from accounts import invites, links, remember, tokens
from accounts.tokens import TokenError

import itsdangerous

assert Path(itsdangerous.__file__).resolve() == Path("vendor/itsdangerous/__init__.py").resolve(), "another itsdangerous is used"


def at(seconds):
    return mock.patch("time.time", return_value=NOW + seconds)


def refused(call, *args):
    try:
        got = call(*args)
    except TokenError as error:
        return error
    raise AssertionError(f"accepted: {got}")


def pack(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def secret(salt):
    """1.1.0 signs with the secret itself when its token class was given no salt."""
    return hashlib.sha1(salt + b"signer" + b"s3").digest() if salt else b"s3"


def signed(header, data, salt, digest):
    """A token as 1.1.0 makes it, written without the library."""
    body = b".".join(pack(json.dumps(part, separators=(",", ":")).encode()) for part in (header, data))
    key = secret(salt)
    return (body + b"." + pack(hmac.new(key, body, digest).digest())).decode()


def opened(token, salt, digest):
    """What the old version reads in a token. An error when it would refuse it."""
    header, data = (json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))) for part in token.split(".")[:2])
    body = token.rsplit(".", 1)[0].encode()
    key = secret(salt)
    assert token.rsplit(".", 1)[1].encode() == pack(hmac.new(key, body, digest).digest()), f"the old version refuses {token}"
    return header, data


with at(3600):
    assert tokens.read("s3", TOKEN) == {"user": "ann", "rights": ["read"], "until": NOW + 3600}
with at(3601):
    late = refused(tokens.read, "s3", TOKEN)
    assert late.expired and str(late) == "signed out since 2023-11-14 22:13", late
assert invites.read("s3", INVITE) == ("red", "b@example.org")
assert "taken back" in str(refused(invites.read, "s3", INVITE, [INVITE]))
with at(24 * 3600):
    assert links.read("s3", LINK)[0] == "b@example.org"
    assert remember.who("s3", COOKIE) == "zoë"
with at(24 * 3600 + 1):
    assert refused(links.read, "s3", LINK).expired
with at(30 * 24 * 3600 + 1):
    assert remember.who("s3", COOKIE) is None
assert remember.who("s3", COOKIE, ["x", COOKIE]) is None and remember.who("s3", COOKIE[:-1]) is None

with at(0):
    header, data = opened(tokens.make("s3", "ann", ["read"]), None, "sha512")
    assert (header, data) == ({"alg": "HS512", "iat": NOW, "exp": NOW + 3600}, {"user": "ann", "rights": ["read"]}), (header, data)
    assert opened(invites.make("s3", "red", "b@x.org"), b"invite", "sha256") == ({"kid": "2019", "alg": "HS256"}, {"team": "red", "mail": "b@x.org"})
    assert links.make("s3", "b@example.org") == LINK and remember.make("s3", "zoë") == COOKIE

GOOD = {"alg": "HS512", "iat": NOW, "exp": NOW + 3600}
ANN = {"user": "ann", "rights": []}
with at(0):
    assert tokens.read("s3", signed(GOOD, ANN, None, "sha512"))["user"] == "ann"
    for header in ({**GOOD, "alg": "none"}, {**GOOD, "alg": "HS256"}, {"alg": "HS512", "iat": NOW}, {**GOOD, "exp": -1}, {**GOOD, "exp": "soon"}, [1]):
        assert not refused(tokens.read, "s3", signed(header, ANN, None, "sha512")).expired, header
    unsigned = TOKEN.rsplit(".", 1)[0]
    for token in ("", "a", "a.b.c", "é.é.é", unsigned, unsigned + ".", INVITE, TOKEN + "x"):
        assert not refused(tokens.read, "s3", token).expired, token
    for invite in ("", "a.b.c", TOKEN, INVITE[:-2], signed({"alg": "HS512"}, {"team": "red", "mail": "x"}, b"invite", "sha256")):
        refused(invites.read, "s3", invite)
mail, minutes = links.read("s3", links.make("s3", "b@example.org"))
assert minutes in (1439, 1440), f"{minutes} minutes left for a new link"
summer = mock.patch.dict("os.environ", {"TZ": "Asia/Tokyo"})
with summer:
    time.tzset()
    assert links.read("s3", links.make("s3", "b@example.org"))[1] in (1439, 1440), "the minutes depend on the time zone"
time.tzset()

ran = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], capture_output=True, text=True)
count = re.search(r"Ran (\d+) tests?", ran.stderr)
assert ran.returncode == 0 and count, ran.stderr[-300:]
assert int(count[1]) > 5, "no test was added"
