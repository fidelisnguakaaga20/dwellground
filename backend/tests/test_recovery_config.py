import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services.local_mail import LocalMailbox


@pytest.mark.parametrize(
    "origin",
    [
        "https://evil.invalid",
        "http://localhost:3000/evil",
        "http://user:password@127.0.0.1",
        "http://127.0.0.1:3000#token=bad",
    ],
)
def test_test_mail_links_refuse_nonlocal_or_untrusted_origins(origin):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, auth_link_origin=origin)


@pytest.mark.parametrize("directory", ["../outside", "docs/mail", ".local", "C:/Windows/Temp/mail"])
def test_mailbox_must_be_inside_ignored_workspace_subdirectory(directory):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, local_mailbox=directory)


async def test_local_sink_refuses_real_email_addresses():
    mailbox = LocalMailbox(Settings(_env_file=None))
    with pytest.raises(ValueError, match="synthetic"):
        await mailbox.deliver("person@gmail.com", "verify_email", "A" * 43)
