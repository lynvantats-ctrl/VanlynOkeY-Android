import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch

import copy_prebuilt_releases as copier


TAG = "Songfile_47998"
TARGET = "eddielynganda/VanlynOkeY-Android"
ASSET = {
    "name": "shubidx",
    "size": 5,
    "digest": "sha256:" + hashlib.sha256(b"index").hexdigest(),
    "browser_download_url": f"https://github.com/{copier.SOURCE}/releases/download/{TAG}/shubidx",
}


class DraftReleaseTests(unittest.TestCase):
    def setUp(self):
        self.source = {"name": "Songs", "assets": [ASSET]}
        self.draft = {
            "tag_name": TAG,
            "draft": True,
            "body": copier.MARKER,
            "assets": [ASSET],
        }

    def test_resumes_uploaded_draft_using_release_listing(self):
        def api(path, *args):
            if path == f"repos/{copier.SOURCE}/releases/tags/{TAG}":
                return self.source
            if path == f"repos/{TARGET}/releases?per_page=100":
                self.assertEqual(args, ("--paginate", "--slurp"))
                return [[self.draft]]
            self.fail(f"Unexpected API request: {path}")

        with patch.object(copier, "api", side_effect=api), patch.object(copier, "gh") as gh:
            copier.copy_release(TAG, TARGET, "commit", {TAG: self.draft})

        gh.assert_called_once_with("release", "edit", TAG, "--repo", TARGET, "--draft=false")

    def test_new_draft_uploads_before_publishing(self):
        draft = {**self.draft, "assets": []}

        def run_curl(command, **kwargs):
            Path(command[command.index("--output") + 1]).write_bytes(b"index")

        def gh(*args):
            if args[:2] == ("release", "upload"):
                draft["assets"].append(ASSET)

        with patch.object(copier, "api", return_value=self.source), \
             patch.object(copier, "list_releases", return_value={TAG: draft}), \
             patch.object(copier, "gh", side_effect=gh) as gh_mock, \
             patch.object(copier.subprocess, "run", side_effect=run_curl):
            copier.copy_release(TAG, TARGET, "commit", {})

        self.assertEqual([call.args[1] for call in gh_mock.call_args_list],
                         ["create", "upload", "edit"])

    def test_does_not_publish_if_draft_assets_changed(self):
        bad_draft = {**self.draft, "assets": [{**ASSET, "size": 0}]}
        with patch.object(copier, "api", return_value=self.source), \
             patch.object(copier, "list_releases", return_value={TAG: bad_draft}), \
             patch.object(copier, "gh") as gh:
            with self.assertRaisesRegex(ValueError, "did not pass verification"):
                copier.copy_release(TAG, TARGET, "commit", {TAG: self.draft})
        gh.assert_not_called()

    def test_does_not_publish_an_unowned_draft(self):
        other_draft = {**self.draft, "body": "Another draft"}
        with patch.object(copier, "api", return_value=self.source), \
             patch.object(copier, "list_releases", return_value={TAG: other_draft}), \
             patch.object(copier, "gh") as gh:
            with self.assertRaisesRegex(ValueError, "Workflow draft .* was not found"):
                copier.copy_release(TAG, TARGET, "commit", {TAG: self.draft})
        gh.assert_not_called()


if __name__ == "__main__":
    unittest.main()
