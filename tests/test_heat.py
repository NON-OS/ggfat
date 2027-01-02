"""Heat and battery: the rules the governor keeps while it paces a model, with recorded values and no Mac.

The live process is paced in test_governor.py. Here are the decisions themselves: the share of time a model may run
after a reading, and the profile the dashboard picks from the battery. These run the real functions."""

import random
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import project_folder  # noqa: F401  first: it points the server at throwaway folders
import governor
import power

LO, HI = governor.LEAST_SHARE, 1.0


class Share(unittest.TestCase):
    def test_the_share_stays_between_the_floor_and_full_speed(self):
        rng = random.Random(20270112)
        for _ in range(4000):
            share = rng.uniform(LO, HI)
            watts = rng.choice([None, 0.0, rng.uniform(0.1, 80)])
            most = rng.choice([None, rng.randint(governor.MIN_WATTS, governor.MAX_WATTS)])
            self.assertTrue(LO <= governor.next_share(share, watts, most) <= HI)
            self.assertTrue(LO <= governor.cooler_share(share, rng.choice([None, *range(6)])) <= HI)

    def test_one_reading_moves_the_share_by_at_most_the_lag_factor(self):
        """Readings lag behind the load: no single reading may swing the share more than MOST_CHANGE, so a spike
        is followed slowly, not chased. (A failed reading, watts None, is a separate rule; see below.)"""
        rng = random.Random(1)
        for _ in range(4000):
            share = rng.uniform(LO, HI)
            watts, most = rng.uniform(0.1, 80), rng.randint(governor.MIN_WATTS, governor.MAX_WATTS)
            after = governor.next_share(share, watts, most)
            self.assertLessEqual(after, min(HI, share / governor.MOST_CHANGE) + 1e-9)
            self.assertGreaterEqual(after, max(LO, share * governor.MOST_CHANGE) - 1e-9)

    def test_hotter_is_never_a_larger_share(self):
        for share in (LO, 0.5, HI):
            shares = [governor.cooler_share(share, heat) for heat in range(5)]
            self.assertEqual(shares, sorted(shares, reverse=True), share)

    def test_a_bigger_draw_is_never_a_larger_share(self):
        most = 12
        shares = [governor.next_share(0.7, w, most) for w in (1, 6, 12, 24, 48, 80)]
        self.assertEqual(shares, sorted(shares, reverse=True), shares)

    def test_it_comes_back_to_full_speed_when_the_limit_is_taken_away(self):
        self.assertEqual(governor.next_share(LO, 80.0, None), HI)

    def test_it_climbs_back_to_full_speed_once_the_mac_is_cool(self):
        share = LO
        for _ in range(40):
            share = governor.cooler_share(share, 0)
        self.assertEqual(share, HI)

    def test_it_climbs_back_to_full_speed_once_the_draw_is_under_the_limit(self):
        share = LO
        for _ in range(40):
            share = governor.next_share(share, 5.0, 12)
        self.assertEqual(share, HI)

    def test_a_steady_overload_settles_at_the_floor_and_a_steady_light_load_at_full(self):
        for watts, most, end in ((80.0, 6, LO), (3.0, 30, HI)):
            share = 0.5
            for _ in range(60):
                share = governor.next_share(share, watts, most)
            self.assertEqual(share, end, (watts, most))


class Profile(unittest.TestCase):
    AC = {"on_ac": True, "percent": 90}
    FULL = {"on_ac": False, "percent": 90}
    LOW = {"on_ac": False, "percent": 15}

    def test_the_profile_follows_the_power_source(self):
        self.assertEqual(power.profile(self.AC), "plugged")
        self.assertEqual(power.profile(self.FULL), "battery")
        self.assertEqual(power.profile(self.LOW), "saver")
        self.assertEqual(power.profile(None), "plugged")                 # a desktop Mac with no battery

    def test_low_power_mode_is_always_saver_even_on_the_charger(self):
        self.assertEqual(power.profile(self.AC, lpm=True), "saver")
        self.assertEqual(power.profile(self.FULL, lpm=True), "saver")

    def test_the_idle_unload_is_shorter_the_tighter_the_power(self):
        minutes = [power.IDLE_UNLOAD_MIN[power.profile(p, lpm)] for p, lpm in
                   ((self.AC, False), (self.FULL, False), (self.LOW, False))]
        self.assertEqual(minutes, [None, 10, 3])

    def test_a_hot_mac_is_told_about_and_rests_longer_the_hotter_it_is(self):
        pauses = [power.cool_pause(h) for h in range(5)]
        self.assertEqual(pauses, sorted(pauses))                         # never shorter as it gets hotter
        self.assertEqual(power.cool_pause(None), 0)
        self.assertEqual([power.cool_pause(h) > 0 for h in range(5)], [False, False, True, True, True])

    def test_short_steps_do_not_each_earn_a_rest(self):
        self.assertEqual([power.cool_pause(2, worked) for worked in (2.6, 15, 16)], [0, 0, 4])


class DroppedReading(unittest.TestCase):
    """set_limit saves a limit only where the machine can be measured, so once a limit is live a None reading is a
    transient miss, not a machine that cannot be limited. A miss must hold the share, not let a hot Mac speed up."""

    def burner(self):
        proc = subprocess.Popen([sys.executable, "-c", "while True: pass"], start_new_session=True)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc

    def test_a_missed_heat_reading_in_keep_cool_holds_the_share(self):
        proc, shares = self.burner(), []
        heat = iter([4, 4, 4, 4, 4, None, None, None, None, None])

        def read_heat():
            shares.append(pacer.share)
            return next(heat, None)

        pacer = governor.Governor(lambda: None, lambda: governor.COOL, read_heat, period=0.02, read_every=0.02)
        pacer.start(proc)
        time.sleep(0.6)
        pacer.stop()
        floor = governor.LEAST_SHARE
        self.assertIn(floor, shares, shares)                       # it did throttle a hot Mac to the floor
        after_floor = shares[shares.index(floor):]
        self.assertTrue(all(s <= floor + 1e-9 for s in after_floor),
                        f"a missed reading let the share climb back up: {shares}")
        proc.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait(timeout=5), -signal.SIGTERM)


if __name__ == "__main__":
    unittest.main()
