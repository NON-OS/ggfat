import unittest
from unittest import mock

from accounts import invites, links, remember, tokens
from accounts.tokens import TokenError

NOW = 1_700_000_000


def at(seconds):
    return mock.patch("time.time", return_value=NOW + seconds)


class Accounts(unittest.TestCase):
    def test_a_token_lasts_an_hour(self):
        with at(0):
            token = tokens.make("s3", "ann", ["read"])
        with at(3600):
            self.assertEqual(tokens.read("s3", token), {"user": "ann", "rights": ["read"], "until": NOW + 3600})
        with at(3601), self.assertRaisesRegex(TokenError, "signed out since 2023-11-14 22:13") as raised:
            tokens.read("s3", token)
        self.assertTrue(raised.exception.expired)

    def test_a_foreign_token_is_refused(self):
        for token in (tokens.make("other", "ann"), "a.b.c", "", invites.make("s3", "red", "b@example.org")):
            with self.subTest(token), self.assertRaises(TokenError) as raised:
                tokens.read("s3", token)
            self.assertFalse(raised.exception.expired)

    def test_an_invitation_can_be_taken_back(self):
        invite = invites.make("s3", "red", "b@example.org")
        self.assertEqual(invites.read("s3", invite), ("red", "b@example.org"))
        with self.assertRaisesRegex(TokenError, "taken back"):
            invites.read("s3", invite, [invite])

    def test_a_link_says_how_long_it_works(self):
        mail, minutes = links.read("s3", links.make("s3", "b@example.org"))
        self.assertEqual(mail, "b@example.org")
        self.assertIn(minutes, (1439, 1440))

    def test_a_cookie_from_before_the_change_counts(self):
        with at(0):
            self.assertEqual(remember.who("s3", "zoë.ZVPxAA.fY2k1VL2kHVY8UEyL9UbfRfyL2U"), "zoë")

    def test_the_cookie_names_the_user(self):
        cookie = remember.make("s3", "ann")
        self.assertEqual(remember.who("s3", cookie), "ann")
        self.assertIsNone(remember.who("s3", cookie, [cookie]))
        self.assertIsNone(remember.who("s3", cookie + "x"))


if __name__ == "__main__":
    unittest.main()
