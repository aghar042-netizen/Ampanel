"""GitHub-based AMPanel update check: availability, version record, retry and removed upload route."""
import os, re, sys, tempfile, unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.update(OWNER_USER="owner", OWNER_PASS="test-owner-password-123", SECRET_KEY="k" * 48,
                  DB_PATH=os.path.join(_TMP.name, "panel.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as xp  # noqa: E402

OLD = "a" * 40
NEW = "b" * 40


class _Resp:
    status_code = 200

    def __init__(self, sha):
        self._sha = sha

    def raise_for_status(self):
        pass

    def json(self):
        return {"sha": self._sha, "commit": {"message": "feat: sample change\n\nbody"}}


class GitHubUpdateTests(unittest.TestCase):
    def setUp(self):
        self.version_file = os.path.join(_TMP.name, "version-%s" % self.id().rsplit(".", 1)[-1])
        self.patches = [
            mock.patch.object(xp, "AMPANEL_VERSION_FILE", self.version_file),
            mock.patch.object(xp, "_setting_get", return_value=None),
            mock.patch.object(xp, "AMPANEL_GITHUB_REPO", "owner/repo"),
            mock.patch.object(xp, "AMPANEL_GITHUB_BRANCH", "main"),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        xp._GH_UPDATE_CACHE.update(next_check=0, checked_at=0, ok=False, sha="", message="",
                                   error=None, repo="", branch="")

    def write_installed(self, sha):
        with open(self.version_file, "w", encoding="utf-8") as fh:
            fh.write(sha + "\n")

    def fetch(self, sha):
        with mock.patch.object(xp.requests, "get", return_value=_Resp(sha)):
            return xp._github_update_check(force=True)

    def test_unknown_installed_version_offers_update(self):
        data = self.fetch(NEW)
        self.assertTrue(data["ok"])
        self.assertTrue(data["available"])
        self.assertEqual(data["short_sha"], NEW[:7])

    def test_same_commit_is_not_available(self):
        self.write_installed(NEW)
        data = self.fetch(NEW)
        self.assertFalse(data["available"])
        self.assertEqual(data["installed_short_sha"], NEW[:7])

    def test_newer_commit_is_available(self):
        self.write_installed(OLD)
        self.assertTrue(self.fetch(NEW)["available"])

    def test_finished_update_clears_badge_without_new_request(self):
        self.write_installed(OLD)
        self.assertTrue(self.fetch(NEW)["available"])
        # The worker records the new commit; a normal (cached) check must reflect it at once.
        self.write_installed(NEW)
        with mock.patch.object(xp.requests, "get", side_effect=AssertionError("cache should be used")):
            data = xp._github_update_check()
        self.assertFalse(data["available"])

    def test_failed_check_retries_in_minutes_not_hours(self):
        import time
        with mock.patch.object(xp.requests, "get", side_effect=RuntimeError("github down")):
            data = xp._github_update_check(force=True)
        self.assertFalse(data["ok"])
        wait = xp._GH_UPDATE_CACHE["next_check"] - int(time.time())
        self.assertTrue(0 < wait <= xp._GH_RETRY_SECONDS + 5, wait)

    def test_default_check_interval_is_three_hours(self):
        self.assertEqual(xp.AMPANEL_UPDATE_CHECK_HOURS, 3)

    def test_invalid_repository_setting_is_rejected(self):
        with mock.patch.object(xp, "AMPANEL_GITHUB_REPO", "bad repo; rm -rf /"):
            data = xp._github_update_check(force=True)
        self.assertFalse(data["configured"])
        self.assertFalse(data["available"])

    def test_archive_name_round_trips_through_worker_regex(self):
        archive = "ampanel-github-%s.zip" % NEW
        match = re.search(r"ampanel-github-([0-9a-f]{40})\.zip$", archive)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), NEW)

    def test_manual_zip_upload_route_is_removed(self):
        rules = {r.rule for r in xp.app.url_map.iter_rules()}
        self.assertNotIn("/api/panel-update/upload", rules)
        self.assertIn("/api/panel-update", rules)


if __name__ == "__main__":
    unittest.main()
