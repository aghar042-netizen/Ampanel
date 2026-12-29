import os
import shutil
import tempfile
import unittest
import zipfile

import botupdate


class ZipUpdaterTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='ampanel-zip-test-')
        self.target = os.path.join(self.root, 'app')
        os.makedirs(self.target)
        with open(os.path.join(self.target, 'app.py'), 'w') as f:
            f.write('old-code')
        with open(os.path.join(self.target, '.env'), 'w') as f:
            f.write('secret-config')
        with open(os.path.join(self.target, 'panel.db'), 'w') as f:
            f.write('runtime-database')
        self.archive = os.path.join(self.root, 'ampanel-release.zip')
        with zipfile.ZipFile(self.archive, 'w') as z:
            z.writestr('ampanel-premium/app.py', 'new-code')
            z.writestr('ampanel-premium/.env', 'must-not-overwrite')
            z.writestr('ampanel-premium/panel.db', 'must-not-overwrite-db')
            z.writestr('../outside.txt', 'unsafe')

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_installs_code_and_preserves_runtime_config(self):
        job = {'steps': 5, 'lines': []}
        changed, backup = botupdate._safe_zip_update(job, {
            'target_dir': self.target, 'zip_path': self.archive, 'zip_root': self.root,
        })
        try:
            with open(os.path.join(self.target, 'app.py')) as f:
                self.assertEqual(f.read(), 'new-code')
            with open(os.path.join(self.target, '.env')) as f:
                self.assertEqual(f.read(), 'secret-config')
            with open(os.path.join(self.target, 'panel.db')) as f:
                self.assertEqual(f.read(), 'runtime-database')
            self.assertEqual(len(changed), 1)
        finally:
            shutil.rmtree(backup, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
