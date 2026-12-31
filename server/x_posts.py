"""Posts on X. Its pages are empty without a login and JavaScript, but X hands out
the text of a single post to anyone at publish.x.com, for sites that show posts."""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from safety import FetchRefused

X_RE = re.compile(r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com(?:/|$)", re.I)
POST_RE = re.compile(X_RE.pattern.replace("(?:/|$)", "") + r"/(\w{1,20})/status(?:es)?/(\d{1,25})(?!\w)", re.I)
CLOSED = "X shows this page only to people who are logged in. A link to one post works"


def address(url: str) -> str:
    """Where to read this link. Refuses the pages of X that nobody can read without a login."""
    if not X_RE.match(url):
        return url
    post = POST_RE.match(url)
    if not post:
        raise FetchRefused(CLOSED)
    return f"https://publish.x.com/oembed?omit_script=1&url=https://x.com/{post[1]}/status/{post[2]}"


def text_of(url: str, raw: bytes, strip: Callable[[str], str]) -> str:
    """The text of what `address(url)` gave."""
    page = raw.decode("utf-8", "replace")
    if not POST_RE.match(url):
        return strip(page)
    try:
        post = json.loads(page)
        return f"A post on X by {post['author_name']}: {strip(post['html'])}"
    except (ValueError, KeyError, TypeError):
        raise FetchRefused("X did not give out this post. It may be deleted or private") from None


def is_post(url: str) -> bool:
    return bool(POST_RE.match(url))
