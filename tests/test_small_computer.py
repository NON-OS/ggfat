"""What a small or slow computer sees: its own speeds, models that do not fit, shorter pages, and files added to a chat."""
import base64
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import backend
import file_text
import passages
import receipt
import speeds
from chat_routes import ChatRoutes, links_in


BOXES = sys.platform == "darwin" or shutil.which("bwrap")
READER = shutil.which("pdftotext")


def pdf(words: str) -> bytes:
    page = f"BT /F1 24 Tf 40 100 Td ({words}) Tj ET".encode() if words else b""
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
             b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
             b"<</Length %d>>stream\n%s\nendstream" % (len(page), page), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, at = b"%PDF-1.4\n", []
    for n, part in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (n, part)
    table = b"".join(b"%010d 00000 n \n" % a for a in at)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + table + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out)


class SmallComputer(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(speeds, "FILE", Path(folder.name) / "speeds.json")
        patch.start()
        self.addCleanup(patch.stop)

    def test_its_own_speed_is_kept_and_short_answers_say_nothing(self):
        speeds.note("a", {"predicted_n": 300, "predicted_per_second": 3.14, "prompt_n": 900, "prompt_per_second": 11.0})
        speeds.note("a", {"predicted_n": 3, "predicted_per_second": 99, "prompt_n": 2, "prompt_per_second": 99})
        speeds.note("b", {})
        self.assertEqual(speeds.seen(), {"a": {"write": 3.1, "read": 11.0}})
        speeds.FILE.write_text("broken")
        self.assertEqual(speeds.seen(), {})

    def test_the_plan_shows_the_speed_measured_here(self):
        speeds.note("a", {"predicted_n": 300, "predicted_per_second": 3.1})
        rows = speeds.onto({"chosen": [{"id": "a", "tok_s": 46, "tok_s_measured": False}], "also_fits": [{"id": "b", "tok_s": 9, "tok_s_measured": False}]})
        self.assertEqual([(r["tok_s"], r["tok_s_measured"]) for r in rows["chosen"] + rows["also_fits"]], [(3.1, True), (9, False)])

    def test_checking_the_files_waits_for_the_answer(self):
        with tempfile.TemporaryDirectory() as d:
            file, asked = Path(d) / "model.gguf", []
            file.write_bytes(b"weights")

            def busy():
                asked.append(1)
                return len(asked) < 3
            with mock.patch("receipt.time.sleep") as slept:
                self.assertEqual(receipt.hash_file(file, busy), receipt.hash_file(file))
            self.assertEqual(slept.call_count, 2)

    def test_a_reply_counts_as_running_until_the_caller_stops_listening(self):
        with mock.patch.object(backend.Backend, "_stream", lambda self, *a: iter("ab")):
            one = backend.Backend()
            reply = one.stream("m", [])
            self.assertFalse(one.busy())
            next(reply)
            self.assertTrue(one.busy())
            reply.close()
            self.assertFalse(one.busy())

    def test_setup_does_not_load_the_app(self):
        """It runs on the Python of the system, 3.9 on a Mac; the app needs 3.10."""
        code = "import sys; sys.path.insert(0, sys.argv[1]); import setup_plan; sys.exit('config' in sys.modules)"
        self.assertEqual(subprocess.run([sys.executable, "-I", "-c", code, str(Path(speeds.__file__).parent)]).returncode, 0)

    def test_a_slow_reader_gets_shorter_pages(self):
        with mock.patch.object(speeds, "GUESS", 15.0):
            self.assertEqual(speeds.page_chars("a"), 5400)
        with mock.patch.object(speeds, "GUESS", 500.0):
            self.assertEqual(speeds.page_chars("a"), 12000)
        speeds.note("a", {"prompt_n": 900, "prompt_per_second": 11.0})
        self.assertEqual(speeds.page_chars("a"), 3960)
        self.assertEqual(speeds.page_chars("a", 3), 2500)
        speeds.note("a", {"prompt_n": 900, "prompt_per_second": 500.0})
        self.assertEqual(speeds.page_chars("a"), 12000)

    def test_a_model_bigger_than_the_memory_is_refused_before_it_loads(self):
        with mock.patch.dict(backend.MODELS, {"m": {"label": "Big", "ram_gb": 13.9}}), mock.patch.object(backend, "memory", lambda: {"total_gb": 7.7}), \
                mock.patch.object(backend.subprocess, "Popen") as started:
            with self.assertRaisesRegex(RuntimeError, "Big needs 13.9 GB of memory and this computer has 7.7"):
                backend.Backend().ensure("m")
            started.assert_not_called()

    def test_the_model_says_how_far_it_has_read(self):
        lines = [{"choices": [{"delta": {}}], "prompt_progress": {"total": 1100, "cache": 100, "processed": 600, "time_ms": 5000}},
                 {"choices": [{"delta": {"content": "hi"}}]},
                 {"choices": [{"delta": {}, "finish_reason": "stop"}], "timings": {"predicted_n": 40, "predicted_per_second": 3.0, "prompt_n": 1000, "prompt_per_second": 9.0}}]
        answer, asked, told = io.BytesIO(b"".join(b"data: " + json.dumps(x).encode() + b"\n\n" for x in lines)), [], []
        b = backend.Backend()
        with mock.patch.object(b, "ensure"), mock.patch.object(backend, "open_local", lambda req, timeout: asked.append(json.loads(req.data)) or answer):
            out = list(b.stream(next(iter(backend.MODELS)), [], on_read=lambda *a: told.append(a)))
        self.assertEqual((out, told), ([("text", "hi")], [(500, 1000, 5.0)]))
        self.assertTrue(asked[0]["return_progress"])
        self.assertEqual(speeds.seen()[next(iter(backend.MODELS))], {"write": 3.0, "read": 9.0})

    def test_empty_think_tags_are_not_shown(self):
        for pieces, want in ((["\n<th", "ink>", "</think>", "\nThe", " page"], "The page"), (["<b", ">bold"], "<b>bold"), (["No", "."], "No.")):
            lines = [*({"choices": [{"delta": {"content": p}}]} for p in pieces), {"choices": [{"delta": {}, "finish_reason": "stop"}]}]
            answer, asked = io.BytesIO(b"".join(b"data: " + json.dumps(x).encode() + b"\n\n" for x in lines)), []
            b = backend.Backend()
            with mock.patch.dict(backend.MODELS, {"m": {"kind": "llama", "always_thinks": True}}), mock.patch.object(b, "ensure"), \
                    mock.patch.object(backend, "open_local", lambda req, timeout, a=answer, s=asked: s.append(json.loads(req.data)) or a):
                self.assertEqual("".join(text for _, text in b.stream("m", [], think=False)), want)
            self.assertEqual(asked[0]["reasoning_budget_tokens"], 0)

    def test_thinking_can_be_given_a_limit(self):
        # only the 180B's template knows the effort "medium"; the 35B's answers it with an error
        for think, want, effort in ((1500, 1500, "medium"), (1500, 1500, None), (True, None, "medium")):
            answer, asked = io.BytesIO(b'data: {"choices": [{"delta": {"content": "x"}, "finish_reason": "stop"}]}\n\n'), []
            b = backend.Backend()
            with mock.patch.dict(backend.MODELS, {"m": {"kind": "llama", "quiet_effort": effort}}), mock.patch.object(b, "ensure"), \
                    mock.patch.object(backend, "open_local", lambda req, timeout, a=answer, s=asked: s.append(json.loads(req.data)) or a):
                list(b.stream("m", [], think=think))
            self.assertEqual(asked[0].get("reasoning_budget_tokens"), want)
            self.assertEqual(asked[0].get("chat_template_kwargs"), {"reasoning_effort": effort} if want and effort else None)

    def test_a_steady_effort_is_the_same_with_and_without_thinking(self):
        """The effort stands in the first line of the prompt: another one there and the model reads everything again."""
        for think, budget in ((False, 0), (700, 700)):
            answer, asked = io.BytesIO(b'data: {"choices": [{"delta": {"content": "x"}, "finish_reason": "stop"}]}\n\n'), []
            b = backend.Backend()
            with mock.patch.dict(backend.MODELS, {"m": {"kind": "llama", "steady_effort": "high"}}), mock.patch.object(b, "ensure"), \
                    mock.patch.object(backend, "open_local", lambda req, timeout, a=answer, s=asked: s.append(json.loads(req.data)) or a):
                list(b.stream("m", [], think=think, purpose="agent"))
            self.assertEqual((asked[0]["chat_template_kwargs"], asked[0]["reasoning_budget_tokens"]), ({"reasoning_effort": "high"}, budget))

    def test_an_answer_that_breaks_off_is_an_error(self):
        half = io.BytesIO(b'data: {"choices": [{"delta": {"content": "half an ans"}}]}\n\n')
        b, got = backend.Backend(), []
        with mock.patch.object(b, "ensure"), mock.patch.object(backend, "open_local", lambda req, timeout: half), \
                self.assertRaisesRegex(RuntimeError, "before the answer was complete"):
            for _, text in b.stream(next(iter(backend.MODELS)), []):
                got.append(text)
        self.assertEqual(got, ["half an ans"])

    def test_a_model_without_a_file_is_an_error_and_not_loading_for_ever(self):
        b = backend.Backend()
        with mock.patch.object(b, "command", side_effect=FileNotFoundError("no .gguf")), mock.patch.object(b, "_port_busy", lambda: False), \
                mock.patch.object(backend, "too_big", lambda key: ""), mock.patch.object(backend, "other_model_servers", lambda port: []), \
                self.assertRaises(FileNotFoundError):
            b.ensure(next(iter(backend.MODELS)))
        self.assertEqual((b.state, b.error, b.busy()), ("error", "no .gguf", False))

    def test_a_chat_longer_than_the_context_loses_its_oldest_messages(self):
        said, asked, chat = [], [], ChatRoutes()
        chat._sse_start, chat._sse = lambda: None, said.append

        def stream(key, messages, **more):
            asked.append(len(messages))
            n = sum(len(m["content"]) for m in messages) // 4
            if n > 8192:
                raise backend.ContextOverflow("too long", n, 8192)
            yield "text", "ok"
        long = [{"role": ("user", "assistant")[i % 2], "content": "x" * 1500} for i in range(40)]
        with mock.patch("chat_routes.BACKEND") as b, mock.patch("chat_routes.SIGNER", None):
            b.stream, b.last_tok_s, b.cut = stream, 3.0, False
            chat._chat({"model": "m", "messages": [*long, {"role": "user", "content": "and now?"}]})
            self.assertEqual([e["messages"] for e in said if e["kind"] == "forgot"], [30])
            self.assertEqual(said[-1]["kind"], "done")
            said.clear()
            chat._chat({"model": "m", "messages": [{"role": "user", "content": "x" * 90000}]})
            self.assertIn("too long for the model", said[-1]["text"])

    def test_links_inside_an_added_file_are_not_fetched(self):
        self.assertEqual(links_in('read example.org\n\n<file name="a.md">\nsee https://secret.example.com\n</file>'), ["https://example.org"])

    def test_the_page_hears_what_was_cut_and_the_model_too(self):
        said, sent = [], []
        page = b"<p>" + b"word " * 3000 + b"</p>"
        chat = ChatRoutes()
        chat._sse_start, chat._sse = lambda: None, said.append
        speeds.note("m", {"prompt_n": 900, "prompt_per_second": 11.0})

        def stream(key, messages, **more):
            sent.extend(messages)
            more["on_read"](5, 10, 1.0)
            yield "text", "ok"
        with mock.patch("chat_routes.BACKEND") as b, mock.patch("chat_routes.TOR") as tor, mock.patch("chat_routes.SIGNER", None):
            b.stream, b.last_tok_s, tor.fetch.return_value, tor.checked = stream, 3.0, page, {}
            chat._chat({"model": "m", "messages": [{"role": "user", "content": "read example.org"}]})
        source = next(e for e in said if e["kind"] == "source")
        self.assertLessEqual(source["chars"], 3960)
        self.assertGreater(source["chars"], 3000)
        self.assertGreater(source["of"], 14000)
        self.assertIn(f"[these are the {source['chars']} of", sent[-1]["content"])
        self.assertIn({"kind": "reading", "done": 5, "total": 10, "seconds": 1.0}, said)

    def test_the_part_that_answers_is_kept(self):
        filler = [f"Paragraph {n} talks about the garden, the weather and the long road to the sea." for n in range(400)]
        filler[333] = "The torque for the M10 bolts is 49 newton metres."
        text = "Workshop handbook. " + " ".join(filler)
        got = passages.fitting(text, "What torque do the M10 bolts need? https://garden.example.org", 2500)
        self.assertLessEqual(len(got), 2500)
        self.assertTrue(got.startswith("Workshop handbook."))
        self.assertIn("49 newton metres", got)
        self.assertIn("[...]", got)
        self.assertEqual(passages.fitting("short", "x", 2500), "short")
        for odd in ("x" * 9000, "wort " * 3000, "a. " * 4000):      # no words of the question, no sentences, no spaces
            self.assertTrue(0 < len(passages.fitting(odd, "torque", 2500)) <= 2500)

    def test_what_is_not_a_pdf_is_refused(self):
        with mock.patch.object(file_text.shutil, "which", lambda _: "/usr/bin/pdftotext"):
            for data, why in ((base64.b64encode(b"hello").decode(), "not a PDF"), ("%%%", "did not arrive whole")):
                with self.assertRaisesRegex(ValueError, why):
                    file_text.pdf_text(data)
        with mock.patch.object(file_text.shutil, "which", lambda _: None), self.assertRaisesRegex(ValueError, "poppler"):
            file_text.pdf_text("")

    @unittest.skipUnless(BOXES, "needs the sandbox")
    def test_a_pdf_is_opened_inside_the_sandbox(self):
        real = shutil.which
        with mock.patch.object(file_text.shutil, "which", lambda name: "/bin/echo" if name == "pdftotext" else real(name)):     # says how it was called
            said = file_text.pdf_text(base64.b64encode(pdf("x")).decode())
        self.assertRegex(said, r"^-layout -enc UTF-8 \S+/in\.pdf -$")
        self.assertEqual(list(file_text.SANDBOX.glob("pdf-*")), [])

    # some computers replace pdftotext with a boxed one of their own, which refuses to run inside a second box
    @unittest.skipUnless(BOXES and READER and Path(READER).resolve().name == "pdftotext", "needs pdftotext itself and the sandbox")
    def test_the_text_of_a_pdf(self):
        self.assertEqual(file_text.pdf_text(base64.b64encode(pdf("Torque 35 Nm")).decode()), "Torque 35 Nm")
        with self.assertRaisesRegex(ValueError, "only pictures"):
            file_text.pdf_text(base64.b64encode(pdf("")).decode())


if __name__ == "__main__":
    unittest.main()
