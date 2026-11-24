"""Decision 197: with a real email sender, real addresses get their links; without one, never."""

import app.main as main_module
from tests.auth.support import post, register

REAL = "real.person@gmail.com"
NEW_PASSWORD = "A different long synthetic passphrase 2026"


class Recorder:
    """Stands in for the Brevo sender: reaches every address, records instead of sending."""

    def __init__(self, settings):
        self.sent = []

    def can_deliver(self, email):
        return True

    async def deliver(self, email, purpose, secret=None):
        self.sent.append((email, purpose, secret))

    async def deliver_notice(self, email, text, link):
        self.sent.append((email, "notice", None))


async def test_real_addresses_get_confirmation_and_reset_links(auth_env, monkeypatch):
    made = []

    def sender(settings):
        made.append(Recorder(settings))
        return made[-1]

    monkeypatch.setattr(main_module, "mailbox_for", sender)
    async with auth_env.client() as client:
        await register(client, REAL)
        outbox = made[-1].sent
        assert [(email, purpose) for email, purpose, _ in outbox] == [(REAL, "verify_email")]
        confirmed = await post(client, "email-verification/confirm", {"token": outbox[0][2]})
        assert confirmed.status_code == 200
        requested = await post(client, "password-reset/request", {"email": REAL})
        assert requested.status_code == 202
        assert outbox[-1][:2] == (REAL, "reset_password")
        reset = await post(
            client, "password-reset/confirm", {"token": outbox[-1][2], "password": NEW_PASSWORD}
        )
        assert reset.status_code == 200
        signed_in = await post(client, "login", {"email": REAL, "password": NEW_PASSWORD})
        assert signed_in.status_code == 200


async def test_the_test_sink_never_sends_links_to_real_addresses(auth_env):
    async with auth_env.client() as client:
        await register(client, REAL)
        await post(client, "password-reset/request", {"email": REAL})
        await post(client, "email-verification/request", {"email": REAL})
    written = [path for path in auth_env.mailbox.glob("*.json")]
    assert written == []
