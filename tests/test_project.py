"""A big project: planned once, one fresh job per milestone, and on to the next only when the tests pass."""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from project_folder import ScriptedAgent, write  # first: it points the server at throwaway folders
import agent
import nonos_local as nl
import project
import project_plan
import project_store
from plan_watch import PlanWatch

PLAN = json.dumps([{"title": "Add", "task": "write add", "check": "2 + 2 is 4"},
                   {"title": "Readme", "task": "write the readme", "check": "it is there"}])
WAIT_SECONDS = 60


class Plan(unittest.TestCase):
    def test_reads_a_plan_with_talk_around_it(self):
        rows = project_plan.parse(f"Here it is:\n```json\n{PLAN}\n```")
        self.assertEqual([r["title"] for r in rows], ["Add", "Readme"])
        self.assertEqual(rows[0]["status"], "open")

    def test_refuses_what_is_not_a_plan(self):
        for bad in ("", "no list", "[]", "[{]", '["x"]', '[{"title": "a", "task": "b"}]',
                    '[{"title": "a", "task": " ", "check": "c"}]', json.dumps(json.loads(PLAN) * 13)):
            with self.subTest(bad=bad[:40]), self.assertRaises(ValueError):
                project_plan.parse(bad)

    def plan_with(self, *replies):
        """Plans with scripted (reply, was it cut) pairs. The milestones and what the model was sent each time."""
        asked, left = [], iter(replies)

        def stream(key, msgs, **kw):
            asked.append((json.dumps(msgs), kw["max_tokens"]))
            reply, nl.BACKEND.cut = next(left)
            yield "text", reply

        self.addCleanup(setattr, nl.BACKEND, "cut", False)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(nl.BACKEND, "stream", stream):
            return project_plan.make("a database", Path(folder), "none", threading.Event(), PlanWatch())[0], asked

    def test_a_plan_that_was_cut_off_is_asked_for_shorter(self):
        # on 28 December a project ended before it began: two plans in a row were cut at the limit, and the model
        # was only told that the JSON was broken
        stones, asked = self.plan_with((PLAN[:-20] + "HALF", True), (PLAN, False))
        self.assertEqual(len(stones), 2)
        self.assertIn("too long", asked[1][0])
        self.assertNotIn("HALF", asked[1][0])
        self.assertEqual(asked[0][1], project_plan.PLAN_TOKENS)

    def test_a_plan_never_takes_more_than_half_a_small_context(self):
        with mock.patch.object(project_plan, "model_ctx", return_value=8192):
            self.assertEqual(self.plan_with((PLAN, False))[1][0][1], 4096)


class Store(unittest.TestCase):
    def test_an_id_never_becomes_a_path_and_a_damaged_file_is_none(self):
        self.assertIsNone(project_store.load("../../etc/passwd"))
        project_store.DIR.mkdir(parents=True, exist_ok=True)
        broken = project_store.DIR / "aaaaaaaaaaaa.json"
        broken.write_text("{")
        self.addCleanup(broken.unlink)
        self.assertIsNone(project_store.load("aaaaaaaaaaaa"))


class Run(ScriptedAgent):
    def setUp(self):
        super().setUp()
        write(self.dir, {"calc.py": self.BAD, "tests/test_calc.py": self.TEST})
        self.projects = project.Projects()
        self.asked = []
        for patch in (mock.patch.object(project, "project_folder", lambda _: self.dir),
                      mock.patch.object(agent.power, "cool_pause", lambda *a: 0),
                      mock.patch.object(agent, "SIGNER", None),
                      mock.patch.object(nl.BACKEND, "last_net", None, create=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def model(self, *replies):
        left = iter(replies)

        def stream(key, msgs, **kw):
            self.asked.append([dict(m) for m in msgs])
            reply = next(left, "DONE: done")
            if isinstance(reply, tuple):
                yield "tool_calls", [{"id": "c", "name": reply[0], "arguments": json.dumps(reply[1])}]
            else:
                yield "text", reply
        patch = mock.patch.object(nl.BACKEND, "stream", stream)
        patch.start()
        self.addCleanup(patch.stop)

    def finish(self, pid):
        end = time.monotonic() + WAIT_SECONDS
        while pid in self.projects._stops:
            self.assertLess(time.monotonic(), end, "the project never ended")
            time.sleep(0.02)
        return project_store.load(pid)

    def go(self, **kw):
        return self.projects.start("a calculator", "driver", **{"auto": True, "folder": "x", "net": "off", "brain": "", **kw})

    def test_every_milestone_starts_fresh_and_knows_the_goal(self):
        self.model(PLAN, ("write_file", {"path": "calc.py", "content": self.GOOD}), "DONE: add works", "DONE: reviewed",
                   ("write_file", {"path": "README.md", "content": "calc"}), "DONE: readme", "DONE: reviewed")
        done = self.finish(self.go()["id"])
        self.assertEqual((done["status"], [m["status"] for m in done["milestones"]]), ("done", ["done", "done"]), done)
        second = next(m for m in self.asked if "milestone 2 of 2" in m[1]["content"])
        self.assertEqual(len(second), 2)                       # nothing of the first conversation is carried
        self.assertIn("a calculator", second[1]["content"])
        self.assertIn("1. [x] Add", second[1]["content"])
        with self.assertRaises(ValueError):
            self.projects.resume(done["id"])

    def test_failing_tests_hold_the_project_and_it_can_carry_on(self):
        self.model(PLAN, *[r for _ in range(project.ATTEMPTS) for r in (
            ("write_file", {"path": "calc.py", "content": self.BAD + "#\n"}), *["DONE: works, trust me"] * 5)])
        held = self.finish(self.go()["id"])
        self.assertEqual((held["status"], [m["status"] for m in held["milestones"]]), ("failed", ["failed", "open"]), held)
        self.assertIn("tests fail", held["why"])
        briefs = {m[1]["content"]: "Run the tests first" in m[1]["content"] for m in self.asked
                  if "milestone 1 of 2" in m[1]["content"]}
        self.assertEqual(list(briefs.values()), [False] + [True] * (project.ATTEMPTS - 1))      # every retry starts there
        self.model(("write_file", {"path": "calc.py", "content": self.GOOD}), "DONE: fixed", "DONE: reviewed", "DONE: readme")
        self.projects.resume(held["id"])
        self.assertEqual(self.finish(held["id"])["status"], "done")

    def test_a_milestone_is_not_done_because_the_model_says_so(self):
        self.model(PLAN, *["DONE: all works"] * 40)                      # it changes nothing, and the test fails
        held = self.finish(self.go()["id"])
        self.assertEqual((held["status"], held["milestones"][0]["status"]), ("failed", "failed"))
        (self.dir / "tests/test_calc.py").unlink()
        self.model(*["DONE: all works"] * 40)                            # nothing changed, and nothing to test it with
        self.projects.resume(held["id"])
        self.assertIn("changed no file", self.finish(held["id"])["why"])

    def test_files_written_by_a_command_are_tested_too(self):
        self.model(PLAN, ("run", {"command": "echo '#' >> calc.py"}), *["DONE: works"] * 60)
        held = self.finish(self.go()["id"])
        self.assertIn("tests fail", held["why"])

    def test_work_from_before_a_crash_counts_and_the_model_hears_of_it(self):
        (self.dir / "tests/test_calc.py").unlink()                        # with no test, only the files show the work
        cut = agent.AGENT.new_job("milestone 1", "driver", True, self.dir)
        self.addCleanup(agent.AGENT.jobs.pop, cut["id"], None)
        agent.AGENT.emit(cut, "tool", name="write_file", args={"path": "calc.py"})
        agent.AGENT.emit(cut, "result", name="write_file", text="wrote calc.py")
        cut = agent.AGENT._from_disk(agent.jobstore.load(cut["id"]))     # what a restart finds
        agent.AGENT.jobs[cut["id"]] = cut
        stones = project_plan.parse(PLAN)
        stones[0].update(status="running", job=cut["id"])
        left = {"id": "c" * 12, "goal": "a calculator", "root": str(self.dir), "model": "driver", "brain": "", "auto": True, "net": "off",
                "status": "running", "why": "", "milestones": stones[:1], "job": cut["id"], "started": 0}
        project_store.save(left)
        self.addCleanup((project_store.DIR / f"{left['id']}.json").unlink)
        self.model(*["DONE: it is all there"] * 20)
        self.projects.resume(left["id"])
        ended = self.finish(left["id"])
        self.assertEqual((ended["status"], ended["milestones"][0]["status"]), ("done", "untested"), ended)
        self.assertIn("GGFAT was closed while it ran", self.asked[0][1]["content"])

    def test_no_usable_plan_ends_with_the_reason(self):
        self.model("I would rather not", "still no")
        ended = self.finish(self.go()["id"])
        self.assertEqual(ended["status"], "failed")
        self.assertIn("no usable plan", ended["why"])

    def test_code_that_gives_orders_switches_asking_back_on(self):
        self.model(PLAN)
        with mock.patch.object(project_plan, "injection_reason", lambda _: "ignore previous"):
            ended = self.finish(self.go()["id"])
        self.assertFalse(ended["auto"])

    def test_one_at_a_time_and_stop_ends_it(self):
        entered, release = threading.Event(), threading.Event()

        def slow(*a, **kw):
            entered.set()
            release.wait(WAIT_SECONDS)
            yield "text", PLAN
        with mock.patch.object(nl.BACKEND, "stream", slow):
            pid = self.go()["id"]
            self.assertTrue(entered.wait(WAIT_SECONDS))
            with self.assertRaises(ValueError):
                self.go()
            self.projects.stop(pid)
            release.set()
            self.assertEqual(self.finish(pid)["status"], "stopped")

    def test_a_plan_shows_how_far_it_is(self):
        half, go_on = threading.Event(), threading.Event()

        def stream(key, msgs, on_read=None, **kw):
            with mock.patch.object(nl.BACKEND, "state", "loading"):
                self.assertEqual(self.projects.current()["now"]["doing"], "loading the model into memory")
            on_read(50, 200, 1.0)
            self.assertIn("25% of 200 tokens", self.projects.current()["now"]["doing"])
            yield "text", PLAN[:PLAN.index("Readme")]
            half.set()
            go_on.wait(WAIT_SECONDS)
            raise RuntimeError("enough")
        with mock.patch.object(nl.BACKEND, "stream", stream):
            pid = self.go()["id"]
            self.assertTrue(half.wait(WAIT_SECONDS))
            now = self.projects.current()["now"]
            go_on.set()
            self.assertNotIn("now", self.finish(pid))
        self.assertEqual(now["titles"], ["Add"])
        self.assertIn("words so far", now["doing"])

    def test_a_review_is_sent_to_an_ordinary_task(self):
        with self.assertRaisesRegex(ValueError, "Turn off Big project"):
            self.projects.start("You are a security auditor. Find exploitable bugs in the vault.\n\nFix: name the change.", "driver",
                                auto=True, folder="x", net="off", brain="")

    def test_an_empty_goal_is_refused_and_a_restart_reads_as_stopped(self):
        with self.assertRaises(ValueError):
            self.projects.start("  ", "driver", auto=True, folder="x", net="off", brain="")
        project_store.save({"id": "b" * 12, "status": "running", "milestones": []})
        self.addCleanup((project_store.DIR / f"{'b' * 12}.json").unlink)
        self.assertEqual(self.projects.current()["status"], "stopped")


if __name__ == "__main__":
    unittest.main()
