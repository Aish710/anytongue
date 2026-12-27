"""A brief failure of the service is retried, but never where a second try could create something twice."""
import os
import unittest
from unittest import mock

from support import app, call

real_sarvam_raw = app.sarvam_raw


class Answer:
    def __init__(self, status):
        self.status_code, self.ok, self.text = status, status < 400, "details"


class Retries(unittest.TestCase):
    def run_call(self, path, *outcomes):
        with mock.patch.dict(os.environ, {"SARVAM_API_KEY": "test"}), \
                mock.patch.object(app, "log_time"), mock.patch.object(app.time, "sleep"), \
                mock.patch.object(app.WEB, "request", side_effect=list(outcomes)) as request:
            try:
                return real_sarvam_raw(path).status_code, request.call_count
            except (RuntimeError, call.requests.RequestException):
                return "failed", request.call_count

    def test_busy_service_is_tried_again(self):
        for status in (429, 502, 503, 504):
            self.assertEqual(self.run_call("/translate", Answer(status), Answer(200)), (200, 2), status)

    def test_dropped_connection_is_tried_again(self):
        drop = call.requests.ConnectionError()
        self.assertEqual(self.run_call("/speech-to-text", drop, Answer(200)), (200, 2))

    def test_gives_up_after_three_tries(self):
        self.assertEqual(self.run_call("/translate", *[Answer(503)] * 3), ("failed", 3))

    def test_a_rejected_request_is_not_repeated(self):
        self.assertEqual(self.run_call("/translate", Answer(400)), ("failed", 1))

    def test_saving_a_voice_is_never_repeated(self):
        self.assertEqual(self.run_call("/voices/create", Answer(503)), ("failed", 1))


if __name__ == "__main__":
    unittest.main()
