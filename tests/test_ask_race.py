import threading
import unittest
from unittest import mock

from support import CallCase, call


class TwoTapsAtOnce(CallCase):
    def test_a_second_request_arriving_during_the_first_sends_nothing(self):
        self.join("me"), self.join("her")
        call.IDEAS["q1"] = "What did you cook?"
        inside, release = threading.Event(), threading.Event()

        def slow(*args):
            inside.set()
            release.wait(5)
            return "translated"

        with mock.patch.object(call, "translate", slow):
            first = threading.Thread(target=lambda: self.post("me", "/ask/q1"))
            first.start()
            self.assertTrue(inside.wait(5))
            release_later = threading.Timer(0.3, release.set)
            release_later.start()
            second = self.post("me", "/ask/q1")
            first.join(5)
        self.assertEqual((second.status_code, len(call.INBOX["her"])), (409, 1))


if __name__ == "__main__":
    unittest.main()
