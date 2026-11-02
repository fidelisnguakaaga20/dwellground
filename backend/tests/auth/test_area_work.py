import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import permissions_for
from app.models.area_observation import (
    AreaAssignment,
    AreaAssignmentEvent,
    AreaCorrection,
    AreaCorrectionEvent,
    AreaObservation,
)
from app.models.auth import User
from app.services import area_observation as areas
from tests.auth.support import csrf, login, migrate, post, register
from tests.auth.test_area_observation import (
    NOTE,
    ON,
    PUBLIC,
    approved,
    assign,
    decide,
    history,
    people,
    publish_pilot,
    submit,
    today,
)
from tests.auth.test_lifecycle import administrator
from tests.auth.test_pilot import approved_payload, record
from tests.auth.test_property import verified_account

pytestmark = pytest.mark.integration
DUTIES = "/api/v1/auth/area-assignments"
CORRECTIONS = "/api/v1/auth/area-corrections"
ASK = "The stretch by the market was unpaved when I walked it last week."


async def tenant_session(auth_env, client, email="tenant@example.com"):
    await verified_account(auth_env, client, email)
    return client


async def stage(auth_env, reporter, admin, geo, tenant=None):
    _, region, first, second, estate = await people(auth_env, reporter, admin, geo)
    await publish_pilot(geo, region, first, second)
    if tenant is not None:
        await tenant_session(auth_env, tenant)
    return first, second, estate


async def request_change(tenant, note, reason="incorrect", body=ASK, **extra):
    return await post(
        tenant,
        "area-corrections",
        {
            "request_id": str(uuid.uuid4()),
            "observation_id": note,
            "reason": reason,
            "body": body,
            **extra,
        },
    )


async def handle(admin, item, decision, version=1, **extra):
    return await post(
        admin,
        f"area-corrections/{item}/decision",
        {"expected_version": version, "decision": decision, **extra},
    )


async def note_on(guest, area):
    return (await guest.get(f"{PUBLIC}/{area}")).json()["observations"]


async def duty_id(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        return await db.scalar(select(AreaAssignment.id).limit(1))


def test_correction_permission_is_for_ordinary_tenants_only():
    assert "area_corrections:submit" in permissions_for(["tenant"])
    assert "area_corrections:submit" in permissions_for(["tenant", "landlord"])
    for roles in (["landlord"], ["field_reporter"], ["administrator"], ["tenant", "administrator"]):
        assert "area_corrections:submit" not in permissions_for(roles)


async def test_reporter_needs_an_open_assignment_for_that_place_and_category(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        first, second, _ = await stage(auth_env, reporter, admin, geo)
        created = await assign(admin, reporter, first, "road_access")
        assert created.status_code == 200 and created.json()["state"] == "open"
        mine = (await reporter.get(DUTIES + "/mine")).json()["items"]
        assert [row["place"] for row in mine] == ["Synthetic Dawaki"] or len(mine) == 1
        body = {
            "request_id": str(uuid.uuid4()),
            "node_id": second,
            "category": "road_access",
            "source_type": "reporter",
            "method": "site_visit",
            "scope": "main_road",
            "observed_on": today().isoformat(),
            "body": NOTE,
        }
        assert (await post(reporter, "area-observations", body)).status_code == 409
        wrong = {**body, "node_id": first, "category": "water"}
        assert (await post(reporter, "area-observations", wrong)).status_code == 409
        right = {**body, "node_id": first}
        item = await post(reporter, "area-observations", right)
        assert item.status_code == 200
        assert (await decide(admin, item.json()["id"])).status_code == 200
        assert (await reporter.get(DUTIES + "/mine")).json()["items"] == []
        again = {**right, "request_id": str(uuid.uuid4())}
        assert (await post(reporter, "area-observations", again)).status_code == 409
        assert await history(auth_env) == 0


async def test_rejected_and_withdrawn_notes_leave_the_assignment_open(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo)
        item = (await submit(admin, reporter, first)).json()["id"]
        assert (await decide(admin, item, "reject", "not_specific")).status_code == 200
        assert len((await reporter.get(DUTIES + "/mine")).json()["items"]) == 1
        retry = (await submit(admin, reporter, first)).json()["id"]
        path = f"area-observations/{retry}/withdraw"
        assert (await post(reporter, path, {"expected_version": 1})).status_code == 200
        assert len((await reporter.get(DUTIES + "/mine")).json()["items"]) == 1
        assert await history(auth_env) == 0


async def test_only_administrators_assign_and_only_eligible_reporters_receive(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as verifier,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo)
        await administrator(auth_env, verifier, email="v@example.com", role="property_verifier")
        assert (await assign(reporter, reporter, first, "water")).status_code == 403
        assert (await assign(verifier, reporter, first, "water")).status_code == 403
        assert (await assign(admin, verifier, first, "water")).status_code == 404
        assert (await assign(admin, admin, first, "water")).status_code == 404
        assert (await reporter.get(DUTIES)).status_code == 403
        assert (await reporter.get(DUTIES + "/reporters")).status_code == 403
        assert (await admin.get(DUTIES + "/mine")).status_code == 403
        listed = (await admin.get(DUTIES + "/reporters")).json()["items"]
        me = (await reporter.get("/api/v1/auth/me")).json()["id"]
        assert [row["id"] for row in listed] == [me]
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(User).where(User.id == uuid.UUID(me)).values(status="suspended")
            )
        refused = await post(
            admin,
            "area-assignments",
            {
                "request_id": str(uuid.uuid4()),
                "assignee_id": me,
                "node_id": first,
                "category": "water",
                "due_on": (today() + timedelta(days=14)).isoformat(),
            },
        )
        assert refused.status_code == 404
        assert (await admin.get(DUTIES + "/reporters")).json()["items"] == []


async def test_assignment_validates_place_dates_duplicates_and_retries(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        first, _, estate = await stage(auth_env, reporter, admin, geo)
        me = (await reporter.get("/api/v1/auth/me")).json()["id"]
        body = {
            "request_id": str(uuid.uuid4()),
            "assignee_id": me,
            "node_id": first,
            "category": "water",
            "due_on": (today() + timedelta(days=91)).isoformat(),
            "replaces_id": None,
        }
        assert (await post(admin, "area-assignments", body)).status_code == 422
        past = (today() - timedelta(days=1)).isoformat()
        assert (await post(admin, "area-assignments", {**body, "due_on": past})).status_code == 422
        due = (today() + timedelta(days=90)).isoformat()
        one = await post(admin, "area-assignments", {**body, "due_on": due})
        two = await post(admin, "area-assignments", {**body, "due_on": due})
        assert one.status_code == two.status_code == 200 and one.json()["id"] == two.json()["id"]
        fresh = {**body, "request_id": str(uuid.uuid4()), "due_on": due}
        assert (await post(admin, "area-assignments", fresh)).status_code == 409
        changed = {**body, "node_id": estate, "due_on": due}
        assert (await post(admin, "area-assignments", changed)).status_code == 409
        locality = {**fresh, "request_id": str(uuid.uuid4()), "node_id": estate}
        assert (await post(admin, "area-assignments", locality)).status_code == 200
        region = (await admin.get(DUTIES)).json()["items"]
        assert len(region) == 2


async def test_concurrent_assignments_leave_one_open_duty(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo)
        results = await asyncio.gather(*(assign(admin, reporter, first, "water") for _ in range(3)))
        assert sorted(result.status_code for result in results) == [200, 409, 409]


async def test_overdue_and_cancelled_assignments_accept_nothing(auth_env, monkeypatch):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo)
        await assign(admin, reporter, first, "road_access")
        real_now = areas.now
        monkeypatch.setattr(areas, "now", lambda: real_now() + timedelta(days=15))
        assert (await reporter.get(DUTIES + "/mine")).json()["items"][0]["overdue"]
        late = await post(
            reporter,
            "area-observations",
            {
                "request_id": str(uuid.uuid4()),
                "node_id": first,
                "category": "road_access",
                "source_type": "reporter",
                "method": "site_visit",
                "scope": "main_road",
                "observed_on": areas.local_date(areas.now()).isoformat(),
                "body": NOTE,
            },
        )
        assert late.status_code == 409 and "due date" in late.json()["detail"]
        monkeypatch.setattr(areas, "now", real_now)
        duty = await duty_id(auth_env)
        path = f"area-assignments/{duty}/cancel"
        assert (await post(reporter, path, {"expected_version": 1})).status_code == 403
        assert (await post(admin, path, {"expected_version": 2})).status_code == 409
        done = await post(admin, path, {"expected_version": 1})
        assert done.status_code == 200 and done.json()["state"] == "cancelled"
        assert (await post(admin, path, {"expected_version": 1})).status_code == 409
        assert (await reporter.get(DUTIES + "/mine")).json()["items"] == []
        assert await history(auth_env) == 0


async def test_assignment_with_a_note_in_review_cannot_be_cancelled(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo)
        item = (await submit(admin, reporter, first)).json()["id"]
        path = f"area-assignments/{await duty_id(auth_env)}/cancel"
        assert (await post(admin, path, {"expected_version": 1})).status_code == 409
        await decide(admin, item, "reject", "not_specific")
        assert (await post(admin, path, {"expected_version": 1})).status_code == 200


async def test_normal_mode_blocks_every_new_write(auth_env):
    async with (
        auth_env.client() as reporter,
        auth_env.client() as admin,
        auth_env.client() as tenant,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        assert (await assign(admin, reporter, first, "water")).status_code == 503
        assert (await request_change(tenant, str(uuid.uuid4()))).status_code == 503
        missing = str(uuid.uuid4())
        assert (
            await post(admin, f"area-assignments/{missing}/cancel", {"expected_version": 1})
        ).status_code == 503  # noqa: E501
        assert (await handle(admin, missing, "review")).status_code == 503
        async with AsyncSession(auth_env.engine) as db:
            assert await db.scalar(select(AreaAssignment.id).limit(1)) is None
            assert await db.scalar(select(AreaCorrection.id).limit(1)) is None


async def test_filing_a_request_changes_nothing_public_until_an_administrator_acts(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        note = await approved(reporter, admin, first)
        shown = (await note_on(guest, first))[0]
        assert shown["dispute_state"] == "undisputed" and shown["corroboration"] == "one_source"
        assert shown["corrected"] is False
        item = await request_change(tenant, note)
        assert item.status_code == 200 and item.json()["state"] == "pending"
        assert (await note_on(guest, first))[0]["dispute_state"] == "undisputed"
        queued = (await admin.get(CORRECTIONS + "/queue")).json()["items"]
        assert [row["id"] for row in queued] == [item.json()["id"]]
        assert "requester" not in str(queued) and "tenant@example.com" not in str(queued)
        review = await handle(admin, item.json()["id"], "review")
        assert review.status_code == 200 and review.json()["state"] == "under_review"
        assert (await note_on(guest, first))[0]["dispute_state"] == "under_review"
        upheld = await handle(admin, item.json()["id"], "uphold", version=2)
        assert upheld.status_code == 200
        view = await guest.get(f"{PUBLIC}/{first}")
        assert view.json()["observations"][0]["dispute_state"] == "disputed"
        assert view.json()["observations"][0]["body"] == NOTE
        for hidden in (ASK, "tenant@example.com", "incorrect"):
            assert hidden not in view.text
        assert (await tenant.get(CORRECTIONS + "/mine")).json()["items"][0]["state"] == "upheld"
        assert await history(auth_env) == 0


async def test_dismissal_clears_the_label_and_tells_the_requester_why(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        note = await approved(reporter, admin, first)
        item = (await request_change(tenant, note)).json()["id"]
        await handle(admin, item, "review")
        assert (await handle(admin, item, "dismiss", version=2)).status_code == 422
        bad = await handle(admin, item, "uphold", version=2, dismissal_reason="not_relevant")
        assert bad.status_code == 422
        done = await handle(admin, item, "dismiss", version=2, dismissal_reason="not_supported")
        assert done.status_code == 200
        assert (await note_on(guest, first))[0]["dispute_state"] == "undisputed"
        mine = (await tenant.get(CORRECTIONS + "/mine")).json()["items"][0]
        assert mine["state"] == "dismissed" and mine["dismissal_reason"] == "not_supported"
        assert (await admin.get(CORRECTIONS + "/queue")).json()["items"] == []
        assert (await handle(admin, item, "review", version=3)).status_code == 409
        again = await request_change(tenant, note)
        assert again.status_code == 200
        assert await history(auth_env) == 0


async def test_requests_are_limited_to_public_notes_and_one_open_per_person(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        unpublished = await approved(reporter, admin, first, category="drainage")
        pending = (await submit(admin, reporter, first, category="water")).json()["id"]
        note = await approved(reporter, admin, first)
        for hidden in (unpublished, pending, str(uuid.uuid4())):
            result = await request_change(tenant, hidden)
            assert result.status_code == 404
            assert result.json()["detail"] == "This note is not available."
        assert (
            await request_change(tenant, note, body="Call 0803 123 4567 for details please.")
        ).status_code == 422  # noqa: E501
        assert (await request_change(tenant, note, body="Too short")).status_code == 422
        reference = str(uuid.uuid4())
        one = await request_change(tenant, note, request_id=reference)
        two = await request_change(tenant, note, request_id=reference)
        assert one.status_code == two.status_code == 200 and one.json() == two.json()
        assert (await request_change(tenant, note)).status_code == 409
        reused = await request_change(tenant, note, request_id=reference, reason="outdated")
        assert reused.status_code == 409
        async with AsyncSession(auth_env.engine) as db:
            assert len((await db.scalars(select(AreaCorrectionEvent))).all()) == 1


async def test_unverified_email_cannot_file_a_request(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo)
        note = await approved(reporter, admin, first)
        assert (await login(tenant, await register(tenant))).status_code == 200
        refused = await request_change(tenant, note)
        assert refused.status_code == 403 and "Verify your email" in refused.json()["detail"]


async def test_two_tenants_may_request_and_a_person_is_rate_limited(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON, area_correction_limit=1) as tenant,
        auth_env.client(**ON) as second,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        await tenant_session(auth_env, second, "second@example.com")
        note = await approved(reporter, admin, first)
        assert (await request_change(tenant, note)).status_code == 200
        assert (await request_change(second, note)).status_code == 200
        assert (await request_change(tenant, note, reason="outdated")).status_code == 429


async def test_staff_and_guests_cannot_file_and_tenants_cannot_handle(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client(**ON) as guest,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        note = await approved(reporter, admin, first)
        assert (await request_change(admin, note)).status_code == 403
        assert (await request_change(reporter, note)).status_code == 403
        assert (await guest.get(CORRECTIONS + "/mine")).status_code == 401
        token = await csrf(guest)
        anonymous = await guest.post(
            CORRECTIONS,
            json={
                "request_id": str(uuid.uuid4()),
                "observation_id": note,
                "reason": "incorrect",
                "body": ASK,
            },
            headers={"X-CSRF-Token": token},
        )
        assert anonymous.status_code == 401
        item = (await request_change(tenant, note)).json()["id"]
        assert (await handle(tenant, item, "review")).status_code == 403
        assert (await handle(reporter, item, "review")).status_code == 403
        assert (await tenant.get(CORRECTIONS + "/queue")).status_code == 403
        assert (await tenant.get(CORRECTIONS + "/upheld")).status_code == 403
        forged = await tenant.post(
            CORRECTIONS,
            json={
                "request_id": str(uuid.uuid4()),
                "observation_id": note,
                "reason": "outdated",
                "body": ASK,
            },
            headers={"X-CSRF-Token": "wrong"},
        )
        assert forged.status_code == 403


async def test_requesters_see_only_their_own_requests(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client(**ON) as second,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        await tenant_session(auth_env, second, "second@example.com")
        note = await approved(reporter, admin, first)
        await request_change(tenant, note)
        assert (await second.get(CORRECTIONS + "/mine")).json()["items"] == []


async def test_concurrent_handling_has_one_outcome(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        note = await approved(reporter, admin, first)
        item = (await request_change(tenant, note)).json()["id"]
        results = await asyncio.gather(
            handle(admin, item, "uphold"),
            handle(admin, item, "dismiss", dismissal_reason="not_relevant"),
        )
        assert sorted(result.status_code for result in results) == [200, 409]
        assert await history(auth_env) == 0


async def test_upheld_note_is_rechecked_through_a_correction_assignment(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client(**ON) as second,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        await tenant_session(auth_env, second, "second@example.com")
        note = await approved(reporter, admin, first)
        item = (await request_change(tenant, note)).json()["id"]
        waiting = (await request_change(second, note)).json()["id"]
        await handle(admin, item, "uphold")
        upheld = (await admin.get(CORRECTIONS + "/upheld")).json()["items"]
        assert [row["id"] for row in upheld] == [item]
        assert (await assign(admin, reporter, first, "water", note)).status_code == 409
        duty = await assign(admin, reporter, first, "road_access", note)
        assert duty.status_code == 200 and duty.json()["replaces_body"] == NOTE
        assert (await admin.get(CORRECTIONS + "/upheld")).json()["items"] == []
        changed = "The stretch by the market was resurfaced and is now fully paved."
        fresh = (await submit(admin, reporter, first, body=changed, replaces_id=note)).json()["id"]
        assert (await note_on(guest, first))[0]["id"] == note
        assert (await decide(admin, fresh)).status_code == 200
        shown = await note_on(guest, first)
        assert [row["id"] for row in shown] == [fresh]
        assert shown[0]["corrected"] is True and shown[0]["dispute_state"] == "undisputed"
        rows = {
            row["id"]: row["state"]
            for row in (await second.get(CORRECTIONS + "/mine")).json()["items"]
        }
        assert rows[waiting] == "superseded"
        assert (await admin.get(CORRECTIONS + "/queue")).json()["items"] == []
        assert await history(auth_env) == 0


async def test_upholding_can_retract_a_note_while_retaining_it(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client(**ON) as second,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        await tenant_session(auth_env, second, "second@example.com")
        note = await approved(reporter, admin, first)
        item = (await request_change(tenant, note, reason="personal_details")).json()["id"]
        other = (await request_change(second, note)).json()["id"]
        wrong = await handle(admin, item, "dismiss", dismissal_reason="not_relevant", retract=True)
        assert wrong.status_code == 422
        assert (await handle(admin, item, "uphold", retract=True)).status_code == 200
        assert await note_on(guest, first) == []
        coverage = (await guest.get(f"{PUBLIC}/{first}")).json()["coverage"]
        assert {row["status"] for row in coverage} == {"not_assessed"}
        assert (await assign(admin, reporter, first, "road_access", note)).status_code == 409
        assert (await request_change(tenant, note)).status_code == 404
        async with AsyncSession(auth_env.engine) as db:
            row = await db.get(AreaObservation, uuid.UUID(note))
            assert row.state == "retracted" and row.body == NOTE
            other_row = await db.get(AreaCorrection, uuid.UUID(other))
            assert other_row.state == "superseded"
        assert (await reporter.get("/api/v1/auth/area-observations/mine")).json()["items"][0][
            "state"
        ] == "retracted"
        assert await history(auth_env) == 0


async def corroborate(auth_env, reporter, other, admin, first):
    await administrator(auth_env, other, email="other@example.com", role="field_reporter")
    earlier = await approved(reporter, admin, first)
    pending = (
        await submit(admin, other, first, body="The road is tarred from the junction inward.")
    ).json()["id"]
    return earlier, pending


async def test_reviewer_records_corroboration_and_the_label_follows_the_partner(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as other,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        _, region, first, second, _ = await people(auth_env, reporter, admin, geo)
        lasting = approved_payload(region, [first, second], information_categories=["road_access"])
        lasting["valid_until"] = (datetime.now(UTC) + timedelta(days=200)).isoformat()
        assert (await record(geo, lasting)).status_code == 200
        earlier, pending = await corroborate(auth_env, reporter, other, admin, first)
        queue = (await admin.get("/api/v1/auth/area-observations/queue")).json()["items"]
        assert [row["id"] for row in queue[0]["candidates"]] == [earlier]
        assert "submitter" not in str(queue)
        wrong = await post(
            admin,
            f"area-observations/{pending}/decision",
            {
                "expected_version": 1,
                "decision": "reject",
                "reason": "not_specific",
                "corroborates_id": earlier,
            },
        )
        assert wrong.status_code == 422
        done = await post(
            admin,
            f"area-observations/{pending}/decision",
            {"expected_version": 1, "decision": "approve", "corroborates_id": earlier},
        )
        assert done.status_code == 200
        labels = {row["id"]: row["corroboration"] for row in await note_on(guest, first)}
        assert labels == {
            earlier: "multiple_independent_sources",
            pending: "multiple_independent_sources",
        }
        real_now = areas.now
        monkeypatch.setattr(areas, "now", lambda: real_now() + timedelta(days=91))
        labels = {row["id"]: row["corroboration"] for row in await note_on(guest, first)}
        assert set(labels.values()) == {"one_source"}
        monkeypatch.setattr(areas, "now", real_now)
        assert await history(auth_env) == 0


async def test_retracting_a_partner_removes_the_corroboration_label(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as other,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        earlier, pending = await corroborate(auth_env, reporter, other, admin, first)
        await post(
            admin,
            f"area-observations/{pending}/decision",
            {"expected_version": 1, "decision": "approve", "corroborates_id": earlier},
        )
        item = (await request_change(tenant, earlier)).json()["id"]
        await handle(admin, item, "uphold", retract=True)
        shown = await note_on(guest, first)
        assert [row["id"] for row in shown] == [pending]
        assert shown[0]["corroboration"] == "one_source"


async def test_corroboration_requires_a_different_submitter_and_matching_current_note(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        first, second, _ = await stage(auth_env, reporter, admin, geo)
        own = await approved(reporter, admin, first)
        elsewhere = await approved(reporter, admin, second)
        pending = (await submit(admin, reporter, first)).json()["id"]
        for target in (own, elsewhere):
            refused = await post(
                admin,
                f"area-observations/{pending}/decision",
                {"expected_version": 1, "decision": "approve", "corroborates_id": target},
            )
            assert refused.status_code == 409
        missing = await post(
            admin,
            f"area-observations/{pending}/decision",
            {"expected_version": 1, "decision": "approve", "corroborates_id": str(uuid.uuid4())},
        )
        assert missing.status_code == 404
        async with AsyncSession(auth_env.engine) as db:
            assert (await db.get(AreaObservation, uuid.UUID(pending))).state == "pending"


async def test_tampered_or_lost_duty_and_request_history_fails_recovery(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client(**ON) as tenant,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo, tenant)
        note = await approved(reporter, admin, first)
        item = (await request_change(tenant, note)).json()["id"]
        await handle(admin, item, "uphold")
        assert await history(auth_env) == 0
        altered = ASK + " Changed."
        async with auth_env.engine.begin() as db:
            await db.execute(update(AreaCorrection).values(body=altered))
        assert await history(auth_env) == 1
        async with auth_env.engine.begin() as db:
            await db.execute(update(AreaCorrection).values(body=ASK))
            await db.execute(
                AreaCorrectionEvent.__table__.delete().where(AreaCorrectionEvent.sequence == 2)
            )
        assert await history(auth_env) == 1
        async with auth_env.engine.begin() as db:
            await db.execute(AreaCorrectionEvent.__table__.delete())
        assert await history(auth_env) == 1
        async with auth_env.engine.begin() as db:
            await db.execute(AreaCorrectionEvent.__table__.delete())
            await db.execute(AreaCorrection.__table__.delete())
            await db.execute(
                update(AreaAssignment).values(due_on=AreaAssignment.due_on + timedelta(days=1))
            )
        assert await history(auth_env) == 1
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(AreaAssignment).values(due_on=AreaAssignment.due_on - timedelta(days=1))
            )
            await db.execute(
                AreaAssignmentEvent.__table__.delete().where(AreaAssignmentEvent.sequence == 2)
            )
        assert await history(auth_env) == 1


async def test_tampering_with_a_corroboration_link_fails_recovery(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as other,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo)
        earlier, pending = await corroborate(auth_env, reporter, other, admin, first)
        assert (await decide(admin, pending)).status_code == 200
        assert await history(auth_env) == 0
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(AreaObservation)
                .where(AreaObservation.id == uuid.UUID(pending))
                .values(corroborates_id=uuid.UUID(earlier))
            )
        assert await history(auth_env) == 1


async def test_downgrade_refuses_retained_assignments(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        first, _, _ = await stage(auth_env, reporter, admin, geo)
        assert (await assign(admin, reporter, first, "water")).status_code == 200
        with pytest.raises(RuntimeError, match="Refusing to delete retained area correction"):
            await migrate(auth_env.database_url, "downgrade", "0031_area_observations")
