"""Checks for the packaged timezone selector data."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
ZONEINFO = Path("dist/common/YAM/Resources/Zoneinfo")


def check_zones(test, directory):
    rows = [
        line.split()
        for line in (directory / "zone.tab").read_text().splitlines()
        if line and not line.startswith("#")
    ]
    test.assertIn("Europe/Stockholm", [row[2] for row in rows])
    for row in rows:
        path = directory / row[2]
        test.assertTrue(path.is_file() and not path.is_symlink(), str(path))

    with (directory / "Europe/Stockholm").open("rb") as f:
        stockholm = ZoneInfo.from_file(f)
    for month, hours in ((1, 1), (7, 2)):
        instant = datetime(2026, month, 1, tzinfo=timezone.utc)
        test.assertEqual(instant.astimezone(stockholm).utcoffset(), timedelta(hours=hours))


class TimezoneDataTest(unittest.TestCase):
    def test_packaged_data(self):
        check_zones(self, ROOT / ZONEINFO)

    @unittest.skipUnless(shutil.which("zic"), "zic is required")
    def test_generator_from_empty_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "src/tools/tz", root / "src/tools/tz")
            (root / ZONEINFO).mkdir(parents=True)
            subprocess.run(["sh", str(ROOT / "scripts/mktzdata.sh")], cwd=root, check=True)
            check_zones(self, root / ZONEINFO)


if __name__ == "__main__":
    unittest.main()
