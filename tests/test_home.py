import unittest

from support import CallCase, call


class HomePage(CallCase):
    def test_the_bare_address_explains_itself_and_reveals_no_link(self):
        reply = call.call.test_client().get("/")
        self.assertEqual(reply.status_code, 200)
        page = reply.get_data(as_text=True)
        self.assertIn("AnyTongue", page)
        for key in call.KEYS:
            self.assertNotIn(key, page)


if __name__ == "__main__":
    unittest.main()
