import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import spec_sync as sync


class SpecSyncTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        directory = patch.object(sync, "SPEC_DIR", self.root)
        directory.start()
        self.addCleanup(directory.stop)
        self.sources = ['{"openapi":"3.0.0","paths":{"/v1":{}}}', "# Versions", "# Deprecations"]

    def refresh(self, sources):
        with patch.object(sync, "fetch_text", side_effect=sources):
            sync.main()

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir()}

    def test_unchanged_sources_preserve_timestamp_and_last_real_diff(self):
        self.refresh(self.sources)
        manifest = self.root / "manifest.json"
        previous = json.loads(manifest.read_bytes())
        previous["generated_at"] = "2026-01-01T00:00:00+00:00"
        manifest.write_text(json.dumps(previous))
        before = self.snapshot()
        self.refresh(self.sources)
        self.assertEqual(self.snapshot(), before)
        self.refresh([*self.sources[:2], "# Changed"])
        self.assertIn(b"updated", self.snapshot()["spec-diff.md"])
        self.assertNotEqual(self.snapshot()["manifest.json"], before["manifest.json"])

    def test_non_markdown_last_source_leaves_all_files_untouched(self):
        self.refresh(self.sources)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.refresh([self.sources[0], "# Updated", "<!DOCTYPE html><html>Login</html>"])
        self.assertEqual(self.snapshot(), before)

    def test_html_and_api_errors_are_rejected(self):
        with self.assertRaises(ValueError):
            sync.normalize_text('{"error":"quota"}', "json")
        for response in ("", "<html>\n# Fake", "Access denied"):
            with self.assertRaises(ValueError):
                sync.normalize_text(response, "text")

    def test_markdown_request_rejects_wrong_mime_type(self):
        with patch.object(sync.urllib.request, "urlopen") as fetch:
            response = fetch.return_value.__enter__.return_value
            response.headers.get_content_type.return_value = "text/html"
            with self.assertRaises(ValueError):
                sync.fetch_text("https://example.invalid", "text")
            self.assertEqual(fetch.call_args.args[0].get_header("Accept"), "text/markdown")


if __name__ == "__main__":
    unittest.main()
