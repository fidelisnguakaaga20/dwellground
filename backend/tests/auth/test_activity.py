"""Decision 225: staff see each contact's stages, never message text, names or contacts."""

import json

import pytest

from tests.auth.test_enquiry import QUESTION, ask, published, reply, tenant
from tests.auth.test_publication import options
from tests.auth.test_report import outcome
from tests.auth.test_viewing import act
from tests.auth.test_viewing import request as request_viewing
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
PATH = "/api/v1/auth/moderation/activity"
ANSWER = "Yes, there is a borehole."


async def test_activity_shows_stages_without_private_details(auth_env, monkeypatch):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as admin,
            auth_env.client(**options(port)) as verifier,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await published(auth_env, owner, admin, verifier, monkeypatch)
            await tenant(auth_env, renter)
            assert (await admin.get(PATH)).json() == {
                "items": [],
                "totals": {
                    "contacts": 0,
                    "owner_replied": 0,
                    "viewings_booked": 0,
                    "rentals_agreed": 0,
                },
            }
            enquiry = (await ask(renter, parent)).json()["id"]
            assert (await renter.get(PATH)).status_code == 403
            assert (await owner.get(PATH)).status_code == 403
            [item] = (await admin.get(PATH)).json()["items"]
            assert item["property_id"] == parent and item["enquiry_id"] == enquiry
            assert item["owner_replied"] is False and item["viewing"] == "none"
            assert item["rental"] == "not_reported"
            assert (await reply(owner, enquiry, ANSWER, 1)).status_code == 200
            viewing = (await request_viewing(renter, parent)).json()["id"]
            assert (await admin.get(PATH)).json()["items"][0]["viewing"] == "asked"
            assert (await act(owner, viewing, "confirm", 1)).json()["state"] == "confirmed"
            assert (await outcome(renter, "enquiry", enquiry, True, 0)).status_code == 200
            view = (await admin.get(PATH)).json()
            [item] = view["items"]
            assert item["owner_replied"] is True and item["rental"] == "tenant_reported"
            assert item["viewing"] == "booked"
            assert view["totals"] == {
                "contacts": 1,
                "owner_replied": 1,
                "viewings_booked": 1,
                "rentals_agreed": 1,
            }
            # Nothing private leaves: no message text, names, emails or phone numbers.
            text = json.dumps(view)
            for private in (QUESTION, ANSWER, "@example.com", "+234", "Tenant", "Owner"):
                assert private not in text
            assert set(item) == {
                "enquiry_id",
                "property_id",
                "area",
                "property_type",
                "bedrooms",
                "contacted_at",
                "owner_replied",
                "viewing",
                "rental",
            }
            # Taking the answer back removes it from the agreed total.
            assert (await outcome(renter, "enquiry", enquiry, False, 1)).status_code == 200
            view = (await admin.get(PATH)).json()
            assert view["items"][0]["rental"] == "not_reported"
            assert view["totals"]["rentals_agreed"] == 0
