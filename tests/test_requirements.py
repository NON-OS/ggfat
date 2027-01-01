"""The installers take every Python package in a fixed version, and only with the contents it had when it was chosen."""
import re
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


class Requirements(unittest.TestCase):
    def setUp(self):
        text = re.sub(r"^\s*#.*\n", "", (SCRIPTS / "requirements.txt").read_text(), flags=re.M)
        self.packages = [p for p in text.replace("\\\n", " ").splitlines() if p.strip()]

    def test_every_package_has_one_version_and_a_hash(self):
        for package in self.packages:
            with self.subTest(package[:40]):
                self.assertRegex(package, r"^[a-z0-9-]+==[0-9][\w.]*( ;[^#]*?)?( +--hash=sha256:[0-9a-f]{64})+$")

    def test_what_ggfat_needs_is_there(self):
        fixed = {p.split("==")[0] for p in self.packages}
        asked = {name.replace("_", "-") for name in re.findall(r"^([a-z_]+)", (SCRIPTS / "requirements.in").read_text(), re.M)}
        self.assertEqual(asked, {"cryptography", "huggingface-hub", "httpx"})
        self.assertLessEqual(asked | {"socksio"}, fixed)

    def test_the_installers_take_nothing_else_from_the_package_index(self):
        for name in ("install.sh", "install-linux.sh"):
            lines = [line for line in (SCRIPTS / name).read_text().splitlines() if re.search(r"\bpip\b.*\binstall\b", line)]
            with self.subTest(name):
                self.assertTrue(any("--require-hashes" in line for line in lines))
                for line in lines:
                    self.assertRegex(line, r"--require-hashes -r|git\+https://\S+@\$LAMQ_COMMIT")


if __name__ == "__main__":
    unittest.main()
