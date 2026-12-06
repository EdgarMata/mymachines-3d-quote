import contextlib
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts import resource_preflight as check


class ResourcePreflightTests(unittest.TestCase):
    def test_platform_detection_prioritizes_physical_wsl_check(self):
        examples = (
            ("6.6.1-microsoft-standard-WSL2", {"CI": "true"}, "wsl"),
            ("6.6.1", {"WSL_INTEROP": "/run/interop"}, "wsl"),
            ("6.6.1", {"GITHUB_ACTIONS": "true"}, "ci"),
            ("6.6.1", {"SSH_CONNECTION": "synthetic"}, "remote"),
            ("6.6.1", {}, "native"),
        )
        for release, environment, expected in examples:
            with self.subTest(environment=environment):
                self.assertEqual(check.detect_profile(release, environment), expected)

    def test_decimal_windows_threshold_boundaries(self):
        floors = tuple(n * check.GB for n in (5, 10, 20))
        for index, threshold in enumerate(floors):
            with self.subTest(threshold=threshold):
                self.assertEqual(check.system_level(threshold - 1, floors), index)
                self.assertEqual(check.system_level(threshold, floors), index + 1)
        self.assertEqual(check.budget_gb("0.0000000001"), 1)

    def test_windows_mount_and_extended_distro_path(self):
        mounts = check.parse_mounts([
            r"1 0 8:16 / / rw - ext4 /dev/sdb rw",
            r"2 1 0:42 / /mnt/Bulk\040Data rw - 9p D:\134 rw,special=with spaces",
        ])
        self.assertEqual(check.mount_for(Path("/tmp"), mounts).filesystem, "ext4")
        bulk = check.mount_for(Path("/mnt/Bulk Data/scratch"), mounts)
        self.assertEqual(check.windows_drive(bulk.source), "D")
        self.assertEqual(check.windows_drive(r"\\?\E:\Distributions\Ubuntu"), "E")

    def test_wsl_rejects_projected_breach_and_unknown_backing(self):
        args = check.arguments(["--operation", "low", "--peak-gb", "0.5",
                                "--windows-drive", "D"])
        root = check.Mount("8:16", Path("/"), "ext4", "/dev/sdb")
        info = {"system": "C:", "temp": r"C:\Temp", "distro": r"C:\Ubuntu",
                "free": {"C": 5_499_999_999, "D": 20_499_999_999}}
        with patch.object(check, "query_windows", return_value=info), contextlib.redirect_stdout(StringIO()):
            self.assertEqual(len(check.check_wsl(args, [root], [])), 2)
            info["free"].update(C=5_500_000_000, D=20_500_000_000)
            self.assertEqual(check.check_wsl(args, [root], []), [])
            foreign = check.Mount("8:32", Path("/other"), "ext4", "/dev/sdc")
            with self.assertRaisesRegex(ValueError, "Physical Windows backing"):
                check.check_wsl(args, [root, foreign], [(Path("/other"), foreign, 99 * check.GB)])
            del info["free"]["D"]
            with self.assertRaisesRegex(ValueError, "D: free space"):
                check.check_wsl(args, [root], [])

    def test_rejects_unknown_peak_and_missing_scratch(self):
        with contextlib.redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            check.arguments(["--operation", "heavy"])
        self.assertEqual(error.exception.code, 2)
        with patch.object(Path, "resolve", side_effect=FileNotFoundError), contextlib.redirect_stderr(StringIO()):
            self.assertEqual(check.main(["--bulk", "/synthetic-missing"]), 2)


if __name__ == "__main__":
    unittest.main()
