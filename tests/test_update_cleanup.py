"""Old update ZIPs are deleted after a successful manual update."""
import os
import shutil
import tempfile
import unittest
import zipfile

import update_cleanup


class PruneTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def make(self, name, age, members=("p/app.py", "p/index.html")):
        path = os.path.join(self.dir, name)
        with zipfile.ZipFile(path, "w") as z:
            for m in members:
                z.writestr(m, "x")
        os.utime(path, (10000 + age, 10000 + age))
        return path

    def names(self):
        return sorted(os.listdir(self.dir))

    def test_keeps_newest_and_never_touches_pending_or_foreign_files(self):
        for i in range(1, 6):
            self.make("ampanel-%d.zip" % i, i)
        self.make("ampanel-6-pending.zip", 6)
        self.make("ampanel-mydata.zip", 0, members=("data.csv",))
        self.make("other.zip", 0)
        count, freed = update_cleanup.prune("ampanel-5.zip", 3, self.dir)
        self.assertEqual(count, 2)
        self.assertGreater(freed, 0)
        self.assertEqual(self.names(), ["ampanel-3.zip", "ampanel-4.zip", "ampanel-5.zip",
                                        "ampanel-6-pending.zip", "ampanel-mydata.zip", "other.zip"])

    def test_nothing_is_deleted_when_off_or_installed_file_unknown(self):
        for i in range(1, 4):
            self.make("ampanel-%d.zip" % i, i)
        for installed, keep in (("ampanel-3.zip", 0), ("missing.zip", 1), (None, 1)):
            self.assertEqual(update_cleanup.prune(installed, keep, self.dir), (0, 0))
        self.assertEqual(len(self.names()), 3)


if __name__ == "__main__":
    unittest.main()
