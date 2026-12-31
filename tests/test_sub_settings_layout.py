"""Tab grouping of Settings > Subscription (static/js/sub-settings-layout.js)."""
import os
import shutil
import subprocess
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

JS = """
const assert = require('assert');
const m = require('./static/js/sub-settings-layout.js');
const g = m.group([{tab:'link'}, 'a', {tab:'app'}, 'b', {tab:'page'}, 'c', null, {tab:'app'}, 'd', {tab:'advanced'}, 'e']);
assert.deepStrictEqual(g, {link:['a'], page:['c'], app:['b','d'], advanced:['e']});
const rows = [{key:'ssl'}, {key:'cur'}, {key:'sync'}];
assert.deepStrictEqual(m.statusFor('link', rows).map(r => r.key), ['ssl','cur']);
assert.deepStrictEqual(m.statusFor('app', rows).map(r => r.key), ['sync']);
assert.deepStrictEqual(m.statusFor('page', rows), []);
"""


class SubSettingsLayoutTest(unittest.TestCase):
    def test_script_is_loaded_before_panel_app(self):
        with open(os.path.join(HERE, "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertLess(html.index("sub-settings-layout.js"), html.index("panel-app.js"))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_grouping(self):
        # Windows may expose node as a .cmd shim that CreateProcess cannot launch
        # directly (WinError 2); use the shell there so the assertions still run.
        cmd = [shutil.which("node"), "-e", JS]
        if os.name == "nt" and cmd[0].lower().endswith((".cmd", ".bat")):
            cmd = subprocess.list2cmdline(cmd)
        r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True,
                           shell=isinstance(cmd, str))
        self.assertEqual(r.returncode, 0, r.stderr)
