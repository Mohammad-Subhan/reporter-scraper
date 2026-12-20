"""Exercise both scheduled scripts without a warehouse, credentials or network."""
import io
import json
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from itertools import chain, repeat
from pathlib import Path
from unittest.mock import Mock, patch

import requests


def reply(status, **body):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return response


class TwitterShutdownTests(unittest.TestCase):
    def setUp(self):
        self.db = Mock(COL_NOMBRE_DEL_REPORTERO="name", COL_TWITTER_X="twitter")
        self.db.fetch_all_reporter_rows.return_value = [
            {"name": "First", "record_id": 1}, {"name": "Second", "record_id": 2}
        ]
        self.gone = reply(410, code="service_discontinued")

    def run_script(self, script, *responses):
        modules = {"bigquery_sync": self.db, "dotenv": Mock()}
        output = io.StringIO()
        replies = chain(responses, repeat(responses[-1], 8))
        with (
            patch.dict(sys.modules, modules),
            patch("time.sleep"),
            redirect_stdout(output),
            patch.dict("os.environ", TWITTER_API_KEY="fake"),
            patch("requests.get", side_effect=replies) as get,
        ):
            runpy.run_path(str(Path(__file__).with_name(script)), run_name="__main__")
        return get.call_count, output.getvalue()

    def test_shutdown_stops_discovery_without_empty_merge(self):
        calls, log = self.run_script("twitter.py", self.gone)
        self.assertEqual(calls, 1)
        self.assertIn("service_discontinued", log)
        self.db.upsert_reporters_merge.assert_not_called()

    def test_page_two_shutdown_does_not_merge_a_partial_batch(self):
        first = reply(200, users=[{"id": "1"}], has_next_page=True, next_cursor="next")
        calls, _ = self.run_script("twitter.py", first, self.gone)
        self.assertEqual(calls, 2)
        self.db.upsert_reporters_merge.assert_not_called()

    def test_shutdown_is_not_a_missing_reporter_or_exhausted_quota(self):
        calls, log = self.run_script("update_twitter.py", self.gone)
        self.assertEqual(calls, 1)
        self.assertIn("service_discontinued", log)
        self.assertNotIn("No Twitter profile found", log)
        self.assertNotIn("quota exhausted", log)
        self.db.update_reporter_twitter_only.assert_not_called()

    def test_402_still_reports_quota(self):
        calls, log = self.run_script("update_twitter.py", reply(402))
        self.assertEqual(calls, 1)
        self.assertIn("quota exhausted", log)

    def test_other_410_still_allows_the_next_lookup(self):
        match = reply(200, users=[{"name": "Second", "screen_name": "example"}])
        calls, log = self.run_script("update_twitter.py", reply(410, code="other"), match)
        self.assertEqual(calls, 2)
        self.assertNotIn("service_discontinued", log)
        self.db.update_reporter_twitter_only.assert_called_once_with(2, "https://x.com/example")
