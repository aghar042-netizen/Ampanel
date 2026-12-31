"""Grouping of the Settings menu (static/js/settings-layout.js)."""
import os
import shutil
import subprocess
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

JS = """
const assert = require('assert');
const m = require('./static/js/settings-layout.js');
const ids = me => m.groupsFor(me, false).flatMap(g => g.items.map(i => i.id)).sort();
assert.deepStrictEqual(ids({role:'owner'}), ['about','api','autoCleanup','backup','logs','notifications','panelAddress','rolePermissions','security','subscription','telegram','theme']);
assert.deepStrictEqual(ids({role:'admin'}), ['brand','security','theme']);
assert.deepStrictEqual(ids({role:'admin', permissions:{manage_own_api_keys:true}}), ['api','brand','security','theme']);
assert.ok(m.groupsFor({role:'admin'}, true).every(g => g.items.length));
"""


class SettingsLayoutTest(unittest.TestCase):
    def test_script_is_loaded_before_panel_app(self):
        with open(os.path.join(HERE, "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertLess(html.index('"static/js/settings-layout.js"'), html.index("panel-app.js"))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_grouping_and_permissions(self):
        # On Windows shutil.which('node') may resolve to a .cmd/.bat shim, which
        # CreateProcess cannot launch directly (WinError 2). Route it through the
        # shell there so the check runs instead of erroring out.
        cmd = [shutil.which("node"), "-e", JS]
        if os.name == "nt" and cmd[0].lower().endswith((".cmd", ".bat")):
            cmd = subprocess.list2cmdline(cmd)
        r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True,
                           shell=isinstance(cmd, str))
        self.assertEqual(r.returncode, 0, r.stderr)
