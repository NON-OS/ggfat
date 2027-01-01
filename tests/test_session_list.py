"""The list of sessions remembers what it read, and forgets what is no longer there."""
import json
import unittest
from unittest import mock

import project_folder  # noqa: F401  first: it points the server at throwaway folders
import jobstore


class SessionList(unittest.TestCase):
    def setUp(self):
        jobstore.DIR.mkdir(parents=True, exist_ok=True)
        self.files = [jobstore.DIR / f"{n:012x}.json" for n in (0xA1, 0xA2)]
        for file in self.files:
            file.write_text(json.dumps({"id": file.stem, "task": "t", "root": "/p", "model": "m", "net": "off", "events": []}))
            self.addCleanup(file.unlink, True)

    def listed(self):
        return {row["id"] for row in jobstore.summaries()} & {file.stem for file in self.files}

    def test_a_job_removed_by_another_program_is_forgotten(self):
        self.assertEqual(self.listed(), {file.stem for file in self.files})
        self.files[0].unlink()
        self.assertEqual(self.listed(), {self.files[1].stem})
        self.assertNotIn(self.files[0].name, jobstore._seen)

    def test_a_job_that_did_not_change_is_read_once(self):
        self.listed()
        with mock.patch.object(jobstore, "_read", side_effect=AssertionError("read again")):
            self.assertEqual(len(self.listed()), 2)


if __name__ == "__main__":
    unittest.main()
