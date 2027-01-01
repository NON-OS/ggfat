"""Holds the energy table's arithmetic, its honesty about thin data, and that it invents no battery size."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bench"))
import throwaway  # noqa: F401  a test loads this before any project module, so it never touches the installed GGFAT
import energy_table


def _root(files: dict) -> str:
    root = Path(tempfile.mkdtemp())
    for name, doc in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc))
    return str(root)


class EnergyTable(unittest.TestCase):
    def test_joules_per_token_from_watts_and_rate(self):
        root = _root({"a.json": {"model": "m", "on_charger": True, "date": "2026-11-01 11:00",
                                 "answer_1000": {"tok_s": 10.0, "watts": 20.0, "tokens": 1000}}})
        row = energy_table.rows_from(root)[0]
        self.assertEqual(row["j_per_token"], 2.0)                 # 20 W / 10 tok/s
        self.assertEqual(row["power"], "charger")
        self.assertEqual(row["missing"], [])

    def test_watts_are_filled_from_joules_per_token_and_the_row_says_so(self):
        root = _root({"b.json": {"model": "m", "sustained_1000": {"tok_s": 8.0, "joules_per_token": 2.0}}})
        row = energy_table.rows_from(root)[0]
        self.assertEqual(row["watts"], 16.0)                      # 2.0 J/tok * 8 tok/s, filled
        self.assertTrue(any("filled" in m for m in row["missing"]))

    def test_the_battery_share_column_is_shown_only_when_a_size_is_given(self):
        root = _root({"c.json": {"model": "m", "answer_1000": {"tok_s": 10.0, "watts": 20.0}}})
        rows = energy_table.rows_from(root)
        without = energy_table.render(rows)
        self.assertNotIn("%batt", without)
        self.assertIn("no battery size was given", without)       # it says why, it does not guess
        with_size = energy_table.render(rows, battery_wh=50.0)
        self.assertIn("%batt", with_size)
        self.assertIn("1.111", with_size)                         # 2000 J / (50 Wh * 3600) = 1.111%

    def test_model_and_power_of_a_2026_12_13_file_come_from_the_readme(self):
        root = _root({"2026-12-13/cool-nonos-1.json": {"sustained_1000": {"tok_s": 9.0, "joules_per_token": 2.0}},
                      "2026-12-13/record/rec-nonos-1.json": {"sustained_1000": {"tok_s": 15.0, "joules_per_token": 1.6}}})
        by_file = {r["file"].replace("\\", "/"): r for r in energy_table.rows_from(root)}
        self.assertEqual(by_file["2026-12-13/cool-nonos-1.json"]["model"], "Qwen3.8 Flash-Next IQ2_XS")
        self.assertEqual(by_file["2026-12-13/cool-nonos-1.json"]["power"], "charger")      # README: the rest on the charger
        self.assertEqual(by_file["2026-12-13/record/rec-nonos-1.json"]["power"], "battery")  # README: record/ on battery

    def test_a_file_with_no_energy_numbers_makes_no_row(self):
        root = _root({"d.json": {"model": "m", "chat": {"gen_tok_s": 46.1, "gen_tok": 384}}})
        self.assertEqual(energy_table.rows_from(root), [])


if __name__ == "__main__":
    unittest.main()
