# accounts

What a user gets to prove who they are. `python3 -m unittest discover -s tests` runs the tests.

- `tokens.py`: access tokens for the app, valid for an hour
- `invites.py`: invitations, valid until somebody takes them back
- `links.py`: links in mails to set a new password, valid for a day
- `remember.py`: the cookie that keeps a user signed in
