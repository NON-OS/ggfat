"""The Linux installer on a system that has just been set up, with made-up programs in place of the package manager."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

INSTALLER = Path(__file__).resolve().parent.parent / "scripts" / "install-linux.sh"
APT = '#!{bash}\necho "$*" >> "{log}"\n[ "$1" != update ] || exit {update}\nexit 9\n'      # 9: the installer ends after the packages


class LinuxInstall(unittest.TestCase):
    def asked_of_apt(self, update: int) -> list[str]:
        folder = Path(tempfile.mkdtemp(prefix="ggfat-install-"))
        self.addCleanup(shutil.rmtree, folder, True)
        programs, log = folder / "bin", folder / "log"
        programs.mkdir()
        for name in ("bash", "dirname", "id"):
            (programs / name).symlink_to(shutil.which(name))
        (programs / "apt-get").write_text(APT.format(bash=shutil.which("bash"), log=log, update=update))
        (programs / "sudo").write_text(f'#!{shutil.which("bash")}\n"$@"\n')
        for name in ("apt-get", "sudo"):
            (programs / name).chmod(0o755)
        done = subprocess.run([shutil.which("bash"), str(INSTALLER)], env={"PATH": str(programs), "HOME": str(folder)},
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(done.returncode, 9, done.stderr)
        return log.read_text().splitlines()

    def test_the_list_of_packages_is_fetched_before_the_packages(self):
        update, install = self.asked_of_apt(update=0)
        self.assertEqual(update.split()[0], "update")
        self.assertIn("bubblewrap", install)

    def test_a_list_that_cannot_be_renewed_does_not_end_the_installation(self):
        self.assertIn("bubblewrap", self.asked_of_apt(update=100)[-1])


if __name__ == "__main__":
    unittest.main()
