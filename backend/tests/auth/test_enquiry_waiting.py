"""Decision 229: an owner is reminded once when a renter's latest message waits a day."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.enquiry import EnquiryMessage
from app.services import enquiry
from tests.auth.test_enquiry import ask, published, reply, tenant
from tests.auth.test_publication import options
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
NOTICES = "/api/v1/auth/notices"


async def age(auth_env, item, sequence, delta):
    async with auth_env.engine.begin() as db:
        await db.execute(
            update(EnquiryMessage)
            .where(
                EnquiryMessage.enquiry_id == uuid.UUID(item),
                EnquiryMessage.sequence == sequence,
            )
            .values(created_at=func.now() - delta)
        )


async def waiting(client):
    items = (await client.get(NOTICES)).json()["items"]
    return [entry for entry in items if entry["kind"] == "enquiry_waiting"]


async def test_owner_is_reminded_once_per_unanswered_renter_message(auth_env, monkeypatch):
    factory = async_sessionmaker(auth_env.engine, expire_on_commit=False)
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            made = await ask(renter, parent)
            assert made.status_code == 200, made.json()
            item = made.json()["id"]
            # A fresh question is not chased.
            assert await enquiry.queue_waiting(factory) == 0
            # After a day without a reply: one reminder to the owner, never repeated.
            await age(auth_env, item, 1, timedelta(hours=25))
            assert await enquiry.queue_waiting(factory) == 1
            assert await enquiry.queue_waiting(factory) == 0
            [notice] = await waiting(owner)
            assert notice["link"] == f"/account/enquiries/{item}"
            assert notice["text"] == "A renter is still waiting for your reply about your house."
            assert not await waiting(renter)
            # Once the owner replies, nothing is waiting.
            assert (await reply(owner, item, "Yes, it is still free.", 1)).status_code == 200
            await age(auth_env, item, 2, timedelta(hours=25))
            assert await enquiry.queue_waiting(factory) == 0
            # A new renter message that waits a day gets its own reminder.
            assert (await reply(renter, item, "Can I see it on Friday?", 2)).status_code == 200
            await age(auth_env, item, 3, timedelta(hours=26))
            assert await enquiry.queue_waiting(factory) == 1
            assert len(await waiting(owner)) == 2
            # Messages older than a week are left alone.
            assert (await reply(owner, item, "Friday works.", 3)).status_code == 200
            assert (await reply(renter, item, "Thank you, see you.", 4)).status_code == 200
            await age(auth_env, item, 5, timedelta(days=8))
            assert await enquiry.queue_waiting(factory) == 0
            assert len(await waiting(owner)) == 2
