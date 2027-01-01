"""`ggfat speed`: every setup starts as cool as the first one, and numbers of uneven starts are not compared."""
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "server")]
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import cool_start


class CoolStart(unittest.TestCase):
    def starts(self, *cooling, level=lambda now: 0, seconds=600):
        """One start after another, each with the temperatures the chip has as the seconds pass. What each one waited and started at."""
        clock, cool, seen = [0.0], cool_start.CoolStart(seconds), []
        for heat_at in cooling:
            begin = clock[0]
            with mock.patch.object(cool_start.time, "monotonic", lambda: clock[0]), mock.patch("builtins.print"), \
                    mock.patch.object(cool_start.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s)), \
                    mock.patch.object(cool_start.chip, "gpu_celsius", lambda heat_at=heat_at, begin=begin: heat_at(clock[0] - begin)), \
                    mock.patch.object(cool_start.power, "thermal_level", lambda begin=begin: level(clock[0] - begin)):
                heat = cool.wait()
            seen.append((clock[0] - begin, heat))
        return seen

    def test_a_hot_gpu_is_waited_for_although_macos_calls_the_mac_cool(self):
        (waited, heat), = self.starts(lambda s: 103 - s / 5)
        self.assertGreater(waited, 200)
        self.assertLessEqual(heat, cool_start.COOL + cool_start.CLOSE)

    def test_a_cool_gpu_starts_at_once(self):
        self.assertEqual(self.starts(lambda s: 52.0), [(0, 52.0)])

    def test_in_a_warm_room_the_first_start_takes_what_it_gets_and_the_others_come_down_to_it(self):
        def room(s):
            return max(66.0, 100 - s / 2)
        (first, at), (second, again) = self.starts(room, room)
        self.assertEqual(at, 66.0)
        self.assertLess(first, 600)
        self.assertLessEqual(again, at + cool_start.CLOSE)
        self.assertGreater(second, 0)

    def test_a_later_start_does_not_take_a_level_that_is_too_warm(self):
        (_, first), (waited, heat) = self.starts(lambda s: 52.0, lambda s: 75.0)
        self.assertEqual((first, waited, heat), (52.0, 600, 75.0))
        self.assertIn("52 and 75 C", cool_start.uneven([{"start_C": first}, {"start_C": heat}]))

    def test_without_a_thermometer_the_level_of_macos_decides(self):
        self.assertEqual(self.starts(lambda s: None, level=lambda s: int(s < 30)), [(30, None)])
        self.assertEqual(cool_start.uneven([{"start_C": None}, {}]), "")

    def test_starts_that_are_close_can_be_compared(self):
        self.assertEqual(cool_start.uneven([{"start_C": heat, "charger": True, "saver": False} for heat in (53.0, None, 57.0)]), "")

    def test_answers_with_and_without_the_charger_are_not_compared(self):
        # the 180B on 1 January: 16.3 tok/s at 750 MHz on battery and 34.1 at 1,430 MHz after the charger went in
        rows = [{"charger": False, "saver": True}, {"charger": True, "saver": False}]
        self.assertIn("the charger was in for some", cool_start.uneven(rows))
        self.assertIn("saved power during some", cool_start.uneven([{**row, "charger": False} for row in rows]))


if __name__ == "__main__":
    unittest.main()
