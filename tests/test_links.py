"""Which words in a chat message are links the dashboard may fetch."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
from chat_routes import ChatRoutes, links_in
from safety import FetchRefused
from tools import strip_html
import x_posts


class Links(unittest.TestCase):
    def test_real_links(self):
        self.assertEqual(links_in("read https://example.org/a and nonos.com please"),
                         ["https://example.org/a", "https://nonos.com"])

    def test_code_words_are_not_domains(self):
        self.assertEqual(links_in("x = re.compile(r'a'); out.append(1); obj.method()"), [])

    def test_code_blocks_are_skipped(self):
        self.assertEqual(links_in("fix this:\n```python\nurl = 'https://api.example.com/v1'\n```"), [])
        self.assertEqual(links_in("see `https://x.com/y` and https://real.org"), ["https://real.org"])

    def test_one_post_on_x_is_read_where_x_gives_it_to_anyone(self):
        door = "https://publish.x.com/oembed?omit_script=1&url=https://x.com/some_one/status/123"
        for link in ("https://x.com/some_one/status/123", "https://twitter.com/some_one/status/123?s=46", "https://mobile.x.com/some_one/status/123/photo/1"):
            self.assertEqual(x_posts.address(link), door)
        for other in ("https://example.com/a/status/1", "https://x.com.evil.org/a/status/1", "https://netflix.com/a", "https://x.company/a/status/1"):
            self.assertEqual(x_posts.address(other), other)
            self.assertFalse(x_posts.is_post(other))
        for closed in ("https://x.com", "https://x.com/some_one", "https://x.com/i/lists/5", "https://x.com/some_one/status/12a"):
            with self.assertRaisesRegex(FetchRefused, "logged in"):
                x_posts.address(closed)
        with self.assertRaisesRegex(FetchRefused, "deleted or private"):
            x_posts.text_of("https://x.com/a/status/1", b"<html>Not found</html>", strip_html)

    def ask(self, question, raw):
        said, sent = [], []
        chat = ChatRoutes()
        chat._sse_start, chat._sse = lambda: None, said.append
        with mock.patch("chat_routes.BACKEND") as b, mock.patch("chat_routes.TOR") as tor, mock.patch("chat_routes.SIGNER", None):
            b.stream = lambda key, messages, **more: sent.extend(messages) or iter([("text", "ok")])
            b.last_tok_s, tor.fetch.return_value, tor.checked = 3.0, raw, {}
            chat._chat({"model": "m", "messages": [{"role": "user", "content": question}]})
        return next(e for e in said if e["kind"] == "source"), sent, tor.fetch

    def test_a_short_post_reaches_the_model(self):
        raw = json.dumps({"author_name": "Ann", "html": "<blockquote><p>It&#39;s out</p></blockquote>"}).encode()
        source, sent, _ = self.ask("what does https://x.com/ann/status/9 say", raw)
        self.assertNotIn("error", source)
        self.assertIn("A post on X by Ann: It's out", sent[-1]["content"])

    def test_a_profile_on_x_is_not_fetched_and_the_model_knows_why(self):
        source, sent, fetch = self.ask("read https://x.com/ann", b"")
        fetch.assert_not_called()
        self.assertEqual(source["error"], x_posts.CLOSED)
        self.assertIn("only to people who are logged in", sent[0]["content"])

    def test_fixture_file(self):
        text = (Path(__file__).resolve().parent.parent / "bench/fixtures/edit_file.py.txt").read_text()
        self.assertEqual(links_in(text), [])


if __name__ == "__main__":
    unittest.main()
