"""Council: what the page is told while one model drafts and another checks."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import nl  # first: it points the server at throwaway folders
import chat_routes


class Page(chat_routes.ChatRoutes):
    def __init__(self, gone_after=None):
        self.sent, self.gone_after = [], gone_after

    def _sse_start(self):
        pass

    def _sse(self, event):
        if self.gone_after == len(self.sent):
            raise BrokenPipeError
        self.sent.append(event)


class Council(unittest.TestCase):
    def run_it(self, replies, page=None):
        self.asked = []

        def stream(key, messages, **more):
            self.asked.append((key, messages[-1]["content"], more.get("think", True)))
            yield from replies[key]
        page = page or Page()
        with mock.patch.object(nl.BACKEND, "stream", stream), mock.patch.object(nl.BACKEND, "ensure"):
            page._council({"messages": [{"role": "user", "content": "why?"}], "drafter": "small", "judge": "big"})
        return page.sent

    def text(self, sent, kind):
        return "".join(e["text"] for e in sent if e["kind"] == kind)

    def test_both_models_are_shown_from_their_first_piece(self):
        sent = self.run_it({"small": [("think", "hm"), ("text", "a draft")], "big": [("think", "check"), ("text", "the answer")]})
        self.assertEqual([self.text(sent, k) for k in ("draft_think", "draft", "think", "text")], ["hm", "a draft", "check", "the answer"])
        self.assertEqual(sent[-1]["kind"], "done")
        self.assertIn("a draft", self.asked[1][1])
        self.assertEqual([think for *_, think in self.asked], [False, True])

    def test_no_draft_or_no_answer_is_an_error_and_not_done(self):
        sent = self.run_it({"small": [("think", "hm")], "big": []})
        self.assertEqual((sent[-1]["kind"], len(self.asked)), ("error", 1))
        sent = self.run_it({"small": [("text", "a draft")], "big": [("think", "...")]})
        self.assertEqual(sent[-1]["kind"], "error")

    def test_stop_while_drafting_never_loads_the_judge(self):
        self.run_it({"small": [("text", "a"), ("text", "b")], "big": [("text", "c")]}, Page(gone_after=3))
        self.assertEqual([key for key, *_ in self.asked], ["small"])


if __name__ == "__main__":
    unittest.main()
