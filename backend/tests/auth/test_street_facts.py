"""SRS-A-004 (decision 223): owners answer street questions; renters who viewed check them."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.models.street_facts import FACTS, StreetFactCheck
from app.models.viewing import Viewing
from app.services import report as report_service
from app.services import street_facts as street_service
from tests.auth.support import PASSWORD, csrf, post
from tests.auth.test_enquiry import tenant
from tests.auth.test_lifecycle import administrator
from tests.auth.test_owner_listing import publish, ready
from tests.auth.test_property import ROOT as PROPERTIES
from tests.auth.test_property import write
from tests.auth.test_publication import availability, options
from tests.auth.test_viewing import request as request_viewing
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration
NOT_SURE = {name: "unknown" for name in FACTS}
ANSWERS = NOT_SURE | {"road": "tarred_bad", "water_source": "borehole", "street_flooding": "often"}


async def street(owner, parent):
    response = await owner.get(f"{PROPERTIES}/{parent}/street")
    assert response.status_code == 200, response.status_code
    assert "no-store" in response.headers["cache-control"]
    return response.json()


async def answer(owner, parent, values, version=None):
    current = await street(owner, parent)
    return await write(
        owner,
        f"/{parent}/street",
        {
            **values,
            "expected_version": current["version"] if version is None else version,
            "expected_property_version": current["property_version"],
        },
    )


async def listed(auth_env, owner, values):
    """A house listed by its owner with these street answers (availability re-confirmed)."""
    parent = await ready(auth_env, owner)
    assert (await answer(owner, parent, values)).status_code == 200
    assert (await availability(owner, parent)).status_code == 200
    assert (await publish(owner, parent)).status_code == 200
    return parent


async def attended(auth_env, renter, parent, days_ago=1):
    viewing = (await request_viewing(renter, parent)).json()["id"]
    async with auth_env.engine.begin() as db:
        await db.execute(
            update(Viewing)
            .where(Viewing.id == uuid.UUID(viewing))
            .values(
                state="completed",
                closed_by="tenant",
                starts_at=datetime.now(UTC) - timedelta(days=days_ago),
            )
        )
    return viewing


async def check(renter, viewing, *verdicts):
    return await post(
        renter,
        f"viewings/{viewing}/street-check",
        {"verdicts": [{"fact": f, "answer": a, "right": r} for f, a, r in verdicts]},
    )


async def public(client, parent):
    response = await client.get(f"/api/v1/listings/{parent}")
    assert response.status_code == 200, response.status_code
    return response.json()


async def test_answers_show_publicly_agreements_count_and_disagreements_stay_private(auth_env):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as renter,
            auth_env.client(**options(port)) as other,
            auth_env.client(**options(port)) as visitor,
        ):
            parent = await listed(auth_env, owner, ANSWERS)
            mine = await street(owner, parent)
            assert {name: mine[name] for name in FACTS} == ANSWERS
            assert mine["agreed"] == {} and mine["disputed"] == []
            # Only answered questions are public; "Not sure" is left out.
            shown = await public(visitor, parent)
            assert shown["street"] == {
                "road": "tarred_bad",
                "water_source": "borehole",
                "street_flooding": "often",
            }
            assert shown["street_agreed"] == {}
            # Search results never carry them.
            assert "street" not in (await visitor.get("/api/v1/listings")).json()["items"][0]
            areas = (await visitor.get("/api/v1/listings/areas")).json()["items"]
            [home] = [item for item in areas if item["houses"] == 1]
            assert (home["road_answered"], home["road_tarred"]) == (1, 1)
            assert (home["water_source_answered"], home["borehole"]) == (1, 1)
            assert (home["flooding_answered"], home["flooding_seen"]) == (1, 1)

            await tenant(auth_env, renter)
            viewing = (await request_viewing(renter, parent)).json()["id"]
            path = f"/api/v1/auth/viewings/{viewing}/street-check"
            status = (await renter.get(path)).json()
            assert status["can_give"] is False and status["answers"] == shown["street"]
            # Not before the viewing is recorded as attended.
            early = await check(renter, viewing, ("road", "tarred_bad", True))
            assert early.status_code == 409
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(Viewing)
                    .where(Viewing.id == uuid.UUID(viewing))
                    .values(
                        state="completed",
                        closed_by="tenant",
                        starts_at=datetime.now(UTC) - timedelta(days=1),
                    )
                )
            assert (await renter.get(path)).json()["can_give"] is True
            # The answer the renter saw must still be the owner's answer.
            stale = await check(renter, viewing, ("road", "untarred", True))
            assert stale.status_code == 409
            unanswered = await check(renter, viewing, ("market", "far", True))
            assert unanswered.status_code == 409
            twice = await check(
                renter, viewing, ("road", "tarred_bad", True), ("road", "tarred_bad", False)
            )
            assert twice.status_code == 422
            given = await check(
                renter, viewing, ("road", "tarred_bad", True), ("street_flooding", "often", False)
            )
            assert given.status_code == 200, given.json()
            assert given.json()["given"] == {"road": True, "street_flooding": False}
            assert given.json()["can_give"] is True  # water source not checked yet
            again = await check(renter, viewing, ("road", "tarred_bad", False))
            assert again.status_code == 409
            # The owner and a stranger cannot check through this viewing.
            assert (await owner.get(path)).status_code == 404
            await tenant(auth_env, other, "other@example.com", "+2348000000303")
            assert (await other.get(path)).status_code == 404

            # Agreements are public as a count; the disagreement is not.
            shown = await public(visitor, parent)
            assert shown["street_agreed"] == {"road": 1}
            assert "False" not in json.dumps(shown) and "dispute" not in json.dumps(shown)
            # The owner learns which answer was questioned, never by whom.
            mine = await street(owner, parent)
            assert mine["agreed"] == {"road": 1} and mine["disputed"] == ["street_flooding"]
            assert "tenant@example.com" not in json.dumps(mine)
            # Staff see the disagreement in moderation, without the renter.
            async with auth_env.client() as staff:
                await administrator(auth_env, staff, email="moderator@example.com")
                moderation = (await staff.get("/api/v1/auth/moderation/feedback")).json()
            [disputed] = moderation["disputed_answers"]
            assert disputed["property_id"] == parent and disputed["fact"] == "street_flooding"
            assert "user" not in json.dumps(disputed) and "tenant" not in json.dumps(disputed)

            # Changing an answer clears every check given for it, and only for it.
            changed = await answer(owner, parent, ANSWERS | {"street_flooding": "sometimes"})
            assert changed.status_code == 200
            assert changed.json()["disputed"] == [] and changed.json()["agreed"] == {"road": 1}
            async with auth_env.engine.connect() as db:
                assert await db.scalar(select(func.count()).select_from(StreetFactCheck)) == 1
            # The renter may now check the new answer.
            assert (
                await check(renter, viewing, ("street_flooding", "sometimes", True))
            ).status_code == 200

            # Both sides find their own part in their data download.
            download = (await post(renter, "privacy/export", {"password": PASSWORD})).json()
            checked = download["street_answers_you_checked"]
            assert {item["question"] for item in checked} == {"road", "street_flooding"}
            owned = (await post(owner, "privacy/export", {"password": PASSWORD})).json()
            [own] = owned["street_answers_you_gave"]
            assert own["listing_id"] == parent and own["water_source"] == "borehole"


async def test_checks_close_after_30_days_and_owner_saves_need_the_current_version(
    auth_env, monkeypatch
):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**options(port)) as owner,
            auth_env.client(**options(port)) as renter,
        ):
            parent = await listed(auth_env, owner, ANSWERS)
            stale = await answer(owner, parent, ANSWERS | {"road": "untarred"}, version=0)
            assert stale.status_code == 409
            bad = await answer(owner, parent, ANSWERS | {"road": "paved"})
            assert bad.status_code == 422
            token = await csrf(owner)
            current = await street(owner, parent)
            forged = await owner.post(
                f"{PROPERTIES}/{parent}/street",
                json={
                    **ANSWERS,
                    "expected_version": current["version"],
                    "expected_property_version": current["property_version"],
                },
            )
            assert forged.status_code == 403 and token
            await tenant(auth_env, renter)
            viewing = await attended(auth_env, renter, parent, days_ago=1)
            late = datetime.now(UTC) + report_service.FEEDBACK_WINDOW
            monkeypatch.setattr(street_service, "utc_now", lambda: late)
            closed = await check(renter, viewing, ("road", "tarred_bad", True))
            assert closed.status_code == 409
            status = (await renter.get(f"/api/v1/auth/viewings/{viewing}/street-check")).json()
            assert status["can_give"] is False
