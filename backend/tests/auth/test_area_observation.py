import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import permissions_for
from app.models.area_observation import AreaObservation, AreaObservationEvent
from app.models.auth import User
from app.services import area_observation as areas
from app.services import media_recovery
from tests.auth.support import migrate, post
from tests.auth.test_geography import add
from tests.auth.test_lifecycle import administrator
from tests.auth.test_pilot import approved_payload, record, setup_registry
from tests.test_media_recovery import recovery_script

pytestmark = pytest.mark.integration
PUBLIC = "/api/v1/areas"
STAFF = "/api/v1/auth/area-observations"
ON = {"area_observations_synthetic": True}
NOTE = "The main road into the area is tarred and two lanes wide."


def today():
    return areas.local_date(datetime.now(UTC))


async def people(auth_env, reporter, admin, geo):
    await administrator(auth_env, reporter, email="reporter@example.com", role="field_reporter")
    await administrator(auth_env, admin, email="reviewer@example.com")
    return await setup_registry(auth_env, geo)


async def publish_pilot(geo, region, first, second, **extra):
    categories = extra.pop("information_categories", ["road_access", "transport", "water"])
    payload = approved_payload(region, [first, second], information_categories=categories, **extra)
    result = await record(geo, payload)
    assert result.status_code == 200
    return payload


async def assign(admin, reporter, node, category, replaces=None):
    me = await reporter.get("/api/v1/auth/me")
    if me.status_code == 200:
        return await post(
            admin,
            "area-assignments",
            {
                "request_id": str(uuid.uuid4()),
                "assignee_id": me.json()["id"],
                "node_id": node,
                "category": category,
                "due_on": (today() + timedelta(days=14)).isoformat(),
                "replaces_id": replaces,
            },
        )


async def submit(admin, reporter, node, category="road_access", body=NOTE, **extra):
    # Refused assignments are expected in boundary cases; the note is then refused too.
    await assign(admin, reporter, node, category, extra.get("replaces_id"))
    return await post(
        reporter,
        "area-observations",
        {
            "request_id": str(uuid.uuid4()),
            "node_id": node,
            "category": category,
            "source_type": "reporter",
            "method": "site_visit",
            "scope": "main_road",
            "observed_on": today().isoformat(),
            "body": body,
            **extra,
        },
    )


async def decide(admin, item, decision="approve", reason=None, version=1):
    return await post(
        admin,
        f"area-observations/{item}/decision",
        {"expected_version": version, "decision": decision, "reason": reason},
    )


async def approved(reporter, admin, node, **extra):
    item = (await submit(admin, reporter, node, **extra)).json()["id"]
    assert (await decide(admin, item)).status_code == 200
    return item


async def history(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        return await areas.history_findings(db)


async def test_normal_mode_collects_nothing_and_guides_are_honestly_empty(auth_env):
    async with (
        auth_env.client() as reporter,
        auth_env.client() as admin,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        response = await guest.get(PUBLIC)
        assert response.status_code == 200 and response.json() == {"items": []}
        assert "no-store" in response.headers["cache-control"]
        assert (await guest.get(f"{PUBLIC}/{first}")).status_code == 404
        assert (await submit(admin, reporter, first)).status_code == 503
        assert (await reporter.get(STAFF + "/mine")).json()["items"] == []
        async with AsyncSession(auth_env.engine) as db:
            assert await db.scalar(select(AreaObservation.id).limit(1)) is None


def test_synthetic_switch_requires_the_owned_test_database(auth_database_url):
    with pytest.raises(ValueError):
        Settings(_env_file=None, environment="development", area_observations_synthetic=True)
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            environment="test",
            database_url="postgresql+asyncpg://a:b@127.0.0.1:15432/dwellground_dev",
            area_observations_synthetic=True,
        )
    assert not Settings(_env_file=None).area_observations_synthetic


async def test_approved_note_is_public_without_staff_identity_or_unknown_values(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        _, region, first, second, _ = await people(auth_env, reporter, admin, geo)
        await publish_pilot(geo, region, first, second)
        item = (await submit(admin, reporter, first)).json()["id"]
        before = await guest.get(f"{PUBLIC}/{first}")
        assert before.json()["observations"] == []
        assert {c["status"] for c in before.json()["coverage"]} == {"not_assessed"}
        queue = (await admin.get(STAFF + "/queue")).json()["items"]
        assert [row["id"] for row in queue] == [item]
        assert (await decide(admin, item)).json()["state"] == "approved"
        assert (await admin.get(STAFF + "/queue")).json()["items"] == []
        listed = await guest.get(PUBLIC)
        assert {row["id"] for row in listed.json()["items"]} == {first, second}
        view = await guest.get(f"{PUBLIC}/{first}")
        assert view.status_code == 200
        note = view.json()["observations"][0]
        assert note["body"] == NOTE and note["review_status"] == "approved"
        assert note["source_type"] == "reporter" and note["method"] == "site_visit"
        assert note["scope"] == "main_road" and note["freshness"] == "current"
        assert note["observed_on"] == today().isoformat()
        assert note["reviewed_on"] == today().isoformat()
        coverage = {c["category"]: c for c in view.json()["coverage"]}
        assert coverage["road_access"]["status"] == "present"
        assert coverage["road_access"]["observation_count"] == 1
        assert coverage["road_access"]["source_types"] == ["reporter"]
        assert coverage["water"]["status"] == "not_assessed"
        assert set(coverage) == {"road_access", "transport", "water"}
        async with AsyncSession(auth_env.engine) as db:
            ids = (await db.scalars(select(User.id))).all()
        for forbidden in (
            "submitter",
            "reviewer",
            "@example.com",
            "Synthetic Resident",
            "decision_reason",
            "SYNTH-",
            "score",
            *[str(value) for value in ids],
        ):
            assert forbidden not in view.text and forbidden not in listed.text
        assert await history(auth_env) == 0


async def test_coverage_withdrawal_expiry_and_categories_are_enforced_on_every_read(
    auth_env, monkeypatch
):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        _, region, first, second, _ = await people(auth_env, reporter, admin, geo)
        other = (await add(geo, "neighborhood", region, "Synthetic Third Area")).json()["id"]
        await approved(reporter, admin, other)
        await approved(reporter, admin, first, category="drainage", body=NOTE)
        await approved(reporter, admin, first)
        payload = await publish_pilot(geo, region, first, second)
        assert (await guest.get(f"{PUBLIC}/{other}")).status_code == 404
        view = (await guest.get(f"{PUBLIC}/{first}")).json()
        assert [row["category"] for row in view["observations"]] == ["road_access"]
        real_now = areas.now
        monkeypatch.setattr(areas, "now", lambda: real_now() + timedelta(days=8))
        assert (await guest.get(PUBLIC)).json() == {"items": []}
        assert (await guest.get(f"{PUBLIC}/{first}")).status_code == 404
        monkeypatch.setattr(areas, "now", real_now)
        withdrawn = {**payload, "state": "withdrawn", "withdrawal_reason": "policy_change"}
        assert (await record(geo, withdrawn)).status_code == 200
        assert (await guest.get(PUBLIC)).json() == {"items": []}
        assert (await guest.get(f"{PUBLIC}/{first}")).status_code == 404


async def test_localities_appear_only_when_the_pilot_includes_them(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        _, region, first, second, estate = await people(auth_env, reporter, admin, geo)
        await approved(reporter, admin, estate)
        payload = await publish_pilot(geo, region, first, second)
        assert (await guest.get(f"{PUBLIC}/{first}")).json()["observations"] == []
        assert (await guest.get(f"{PUBLIC}/{estate}")).status_code == 404
        assert (await record(geo, {**payload, "include_localities": True})).status_code == 200
        notes = (await guest.get(f"{PUBLIC}/{first}")).json()["observations"]
        assert [row["place"] for row in notes] == ["Synthetic Estate"]


@pytest.mark.parametrize(
    ("category", "text", "problem"),
    [
        ("transport", "Buses stop by the junction and cost ₦500 to the city.", "fares"),
        ("transport", "Shared taxis run to the city centre for 300 naira a seat.", "fares"),
        ("commuting", "A taxi to the city centre usually charges 2k in the morning.", "fares"),
        ("commuting", "The journey to the city centre takes 45 minutes by taxi.", "journey"),
        ("commuting", "Expect about an hour to reach the central district by bus.", "journey"),
        ("transport", "Buses take 2 hrs to reach the central area in the morning.", "journey"),
        ("road_access", "Contact the caretaker at caretaker@example.com for directions.", "Remove"),
        ("road_access", "Call the caretaker on 0803 123 4567 before visiting the road.", "Remove"),
        ("amenities", "See the market list online at https://example.com for details.", "Remove"),
        ("amenities", "See the market details on the page at market-example.com please.", "Remove"),
        ("amenities", "Follow the market on social media at @syntheticmarket today.", "Remove"),
        ("drainage", "The whole of this neighbourhood is completely flood-free.", "Describe"),
        ("drainage", "Residents say the street never floods during the rains.", "Describe"),
        ("electricity", "Power supply here is available 24/7 from the local grid.", "Describe"),
        ("road_access", "The road stays open year-round for all ordinary vehicles.", "Describe"),
        ("road_access", "This is a very safe area with a guaranteed quiet road.", "Describe"),
    ],
)
async def test_text_rules_reject_numbers_contacts_and_unsupported_claims(category, text, problem):
    with pytest.raises(HTTPException) as failure:
        areas.check_body(category, areas.clean_body(text))
    assert failure.value.status_code == 422 and problem in failure.value.detail


@pytest.mark.parametrize(
    ("category", "text"),
    [
        ("transport", "Shared taxis and buses stop by the main junction near the market."),
        ("commuting", "Morning traffic builds towards the expressway; leave early if you can."),
        ("water", "Most compounds visited used boreholes; one used a shared street tap."),
        ("road_access", "A 300 metre stretch beside the school was unpaved at the visit."),
    ],
)
async def test_useful_written_notes_pass_the_text_rules(category, text):
    areas.check_body(category, areas.clean_body(text))


def test_hidden_and_oversized_text_is_rejected():
    for value in ("short", "x" * 1001, NOTE + "\u200b", NOTE + "\x00"):
        with pytest.raises(HTTPException):
            areas.clean_body(value)
    assert areas.clean_body("  " + NOTE.replace(" ", "\n  ")) == NOTE


async def test_text_rules_apply_through_the_api_and_store_nothing(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        bad = "Shared taxis to the city take 45 minutes and cost ₦500 each."
        result = await submit(admin, reporter, first, category="commuting", body=bad)
        assert result.status_code == 422 and "fares" in result.json()["detail"]
        async with AsyncSession(auth_env.engine) as db:
            assert await db.scalar(select(AreaObservation.id).limit(1)) is None


@pytest.mark.parametrize(
    "role", ["property_verifier", "privileged_administrator", "founder_private"]
)
async def test_other_staff_roles_cannot_submit_or_review(role, auth_env):
    async with auth_env.client(**ON) as staff:
        await administrator(auth_env, staff, role=role)
        node, item = str(uuid.uuid4()), str(uuid.uuid4())
        assert (await submit(staff, staff, node)).status_code == 403
        assert (await decide(staff, item)).status_code == 403
        assert (await staff.get(STAFF + "/queue")).status_code == 403
        assert (await staff.get(STAFF + "/mine")).status_code == 403
        assert (await staff.get(STAFF + "/places")).status_code == 403


def test_permissions_require_the_sole_role():
    assert "area_observations:submit" in permissions_for(["field_reporter"])
    assert "area_observations:review" in permissions_for(["administrator"])
    assert "area_observations:review" not in permissions_for(["field_reporter"])
    assert "area_observations:submit" not in permissions_for(["administrator"])
    for roles in (
        ["field_reporter", "landlord"],
        ["field_reporter", "administrator"],
        ["administrator", "property_verifier"],
    ):
        granted = permissions_for(roles)
        assert not {"area_observations:submit", "area_observations:review"} & granted


async def test_guest_csrf_and_cross_role_boundaries(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
        auth_env.client(**ON) as guest,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        for path in ("/mine", "/queue", "/places"):
            assert (await guest.get(STAFF + path)).status_code == 401
        assert (await submit(admin, guest, first)).status_code == 401
        forged = await reporter.post(
            STAFF,
            json={
                "request_id": str(uuid.uuid4()),
                "node_id": first,
                "category": "road_access",
                "source_type": "reporter",
                "method": "site_visit",
                "scope": "main_road",
                "observed_on": today().isoformat(),
                "body": NOTE,
            },
            headers={"X-CSRF-Token": "wrong"},
        )
        assert forged.status_code == 403
        assert (await submit(admin, admin, first)).status_code == 403
        item = (await submit(admin, reporter, first)).json()["id"]
        assert (await decide(reporter, item)).status_code == 403
        assert (await admin.get(STAFF + "/mine")).status_code == 403


async def test_self_review_is_refused_by_service_and_database(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        item = (await submit(admin, reporter, first)).json()["id"]
        async with auth_env.engine.begin() as db:
            actor = await db.scalar(select(User.id).where(User.email == "reviewer@example.com"))
            await db.execute(update(AreaObservation).values(submitter_id=actor))
        assert (await decide(admin, item)).status_code == 403
        with pytest.raises(IntegrityError):
            async with auth_env.engine.begin() as db:
                await db.execute(
                    update(AreaObservation).values(
                        state="approved",
                        version=2,
                        reviewer_id=actor,
                        decided_at=datetime.now(UTC),
                    )
                )


async def test_stale_repeated_and_concurrent_decisions_have_one_outcome(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        item = (await submit(admin, reporter, first)).json()["id"]
        assert (await decide(admin, item, version=2)).status_code == 409
        assert (await decide(admin, item, "reject")).status_code == 422
        assert (await decide(admin, item, "approve", "not_specific")).status_code == 422
        results = await asyncio.gather(
            decide(admin, item), decide(admin, item, "reject", "not_specific")
        )
        assert sorted(result.status_code for result in results) == [200, 409]
        assert (await decide(admin, item)).status_code == 409
        withdrawn = await post(
            reporter, f"area-observations/{item}/withdraw", {"expected_version": 1}
        )
        assert withdrawn.status_code == 409
        assert await history(auth_env) == 0


async def test_rejection_keeps_reason_private_and_nothing_public(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        _, region, first, second, _ = await people(auth_env, reporter, admin, geo)
        await publish_pilot(geo, region, first, second)
        item = (await submit(admin, reporter, first)).json()["id"]
        result = await decide(admin, item, "reject", "unsupported_source")
        assert result.json()["state"] == "rejected"
        mine = (await reporter.get(STAFF + "/mine")).json()["items"]
        assert mine[0]["decision_reason"] == "unsupported_source"
        assert (await guest.get(f"{PUBLIC}/{first}")).json()["observations"] == []


async def test_submitter_withdraws_only_their_own_unreviewed_note(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as other,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        await administrator(auth_env, other, email="other@example.com", role="field_reporter")
        item = (await submit(admin, reporter, first)).json()["id"]
        path = f"area-observations/{item}/withdraw"
        assert (await post(other, path, {"expected_version": 1})).status_code == 404
        assert (await post(reporter, path, {"expected_version": 2})).status_code == 409
        done = await post(reporter, path, {"expected_version": 1})
        assert done.status_code == 200 and done.json()["state"] == "withdrawn"
        assert (await admin.get(STAFF + "/queue")).json()["items"] == []
        assert (await decide(admin, item)).status_code == 409
        assert (await reporter.get(STAFF + "/mine")).json()["items"][0]["state"] == "withdrawn"
        assert await history(auth_env) == 0


async def test_lost_response_retry_is_idempotent_and_references_never_overwrite(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        reference = str(uuid.uuid4())
        one = await submit(admin, reporter, first, request_id=reference)
        two = await submit(admin, reporter, first, request_id=reference)
        assert one.status_code == two.status_code == 200 and one.json() == two.json()
        changed = await submit(
            admin, reporter, first, request_id=reference, body=NOTE + " Changed."
        )
        assert changed.status_code == 409
        async with AsyncSession(auth_env.engine) as db:
            assert len((await db.scalars(select(AreaObservationEvent))).all()) == 1


async def test_dates_set_deadlines_and_outdated_notes_stay_labelled(auth_env, monkeypatch):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        _, region, first, second, _ = await people(auth_env, reporter, admin, geo)
        future = (today() + timedelta(days=1)).isoformat()
        assert (await submit(admin, reporter, first, observed_on=future)).status_code == 422
        old = (today() - timedelta(days=91)).isoformat()
        assert (await submit(admin, reporter, first, observed_on=old)).status_code == 422
        commute = "Morning traffic builds towards the expressway from the junction."
        item = await approved(reporter, admin, first, category="transport", body=commute)
        async with AsyncSession(auth_env.engine) as db:
            row = await db.get(AreaObservation, uuid.UUID(item))
            assert row.review_due_on == today() + timedelta(days=60)
        far = approved_payload(region, [first, second], information_categories=["transport"])
        far["valid_until"] = (datetime.now(UTC) + timedelta(days=200)).isoformat()
        assert (await record(geo, far)).status_code == 200
        real_now = areas.now
        monkeypatch.setattr(areas, "now", lambda: real_now() + timedelta(days=60))
        current = (await guest.get(f"{PUBLIC}/{first}")).json()
        assert current["observations"][0]["freshness"] == "current"
        monkeypatch.setattr(areas, "now", lambda: real_now() + timedelta(days=61))
        view = (await guest.get(f"{PUBLIC}/{first}")).json()
        assert view["observations"][0]["freshness"] == "outdated"
        assert view["observations"][0]["body"] == commute
        assert view["coverage"][0]["status"] == "outdated"


@pytest.mark.parametrize(
    ("category", "days"),
    [
        ("road_access", 90),
        ("water", 60),
        ("electricity", 60),
        ("transport", 60),
        ("commuting", 30),
        ("amenities", 90),
        ("drainage", 90),
    ],
)
def test_review_deadlines_match_the_contract(category, days):
    assert areas.REVIEW_DAYS[category] == days


async def test_correction_replaces_only_after_approval_and_keeps_history(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
        auth_env.client() as guest,
    ):
        _, region, first, second, _ = await people(auth_env, reporter, admin, geo)
        await publish_pilot(geo, region, first, second)
        original = await approved(reporter, admin, first)
        changed = "The main road into the area was resurfaced and now has drainage channels."
        draft = await submit(admin, reporter, first, body=changed, replaces_id=original)
        assert draft.status_code == 200
        second_try = await submit(admin, reporter, first, body=changed, replaces_id=original)
        assert second_try.status_code == 409
        mismatch = await submit(admin, reporter, second, body=changed, replaces_id=original)
        assert mismatch.status_code == 409
        wrong = await submit(
            admin, reporter, first, category="water", body=changed, replaces_id=original
        )
        assert wrong.status_code == 409
        notes = (await guest.get(f"{PUBLIC}/{first}")).json()["observations"]
        assert [row["id"] for row in notes] == [original]
        rejected = await decide(admin, draft.json()["id"], "reject", "not_specific")
        assert rejected.status_code == 200
        notes = (await guest.get(f"{PUBLIC}/{first}")).json()["observations"]
        assert [row["id"] for row in notes] == [original]
        better = await submit(admin, reporter, first, body=changed, replaces_id=original)
        assert better.status_code == 200
        assert (await decide(admin, better.json()["id"])).status_code == 200
        notes = (await guest.get(f"{PUBLIC}/{first}")).json()["observations"]
        assert [row["id"] for row in notes] == [better.json()["id"]]
        assert notes[0]["body"] == changed
        stale = await submit(admin, reporter, first, body=changed, replaces_id=original)
        assert stale.status_code == 409
        async with AsyncSession(auth_env.engine) as db:
            row = await db.get(AreaObservation, uuid.UUID(original))
            assert row.state == "replaced" and row.body == NOTE
            actions = (
                await db.scalars(
                    select(AreaObservationEvent.action)
                    .where(AreaObservationEvent.observation_id == row.id)
                    .order_by(AreaObservationEvent.sequence)
                )
            ).all()
            assert actions == ["submitted", "approved", "replaced"]
        assert await history(auth_env) == 0


async def test_concurrent_corrections_leave_one_live_replacement(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        original = await approved(reporter, admin, first)
        results = await asyncio.gather(
            *(submit(admin, reporter, first, replaces_id=original) for _ in range(3))
        )
        assert sorted(result.status_code for result in results) == [200, 409, 409]


async def test_public_reads_are_rate_limited_by_client_and_paginated(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
        auth_env.client(area_public_read_ip_limit=2) as guest,
    ):
        _, region, first, second, _ = await people(auth_env, reporter, admin, geo)
        await publish_pilot(geo, region, first, second)
        for index in range(21):
            await approved(reporter, admin, first, body=f"{NOTE} Stop number {index} noted.")
        assert (await guest.get(f"{PUBLIC}/{first}")).json()["has_more"]
        assert len((await guest.get(f"{PUBLIC}/{first}?page=2")).json()["observations"]) == 1
        assert (await guest.get(PUBLIC)).status_code == 429


async def test_tampering_and_lost_history_fail_recovery_and_downgrade_refuses(auth_env):
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        item = await approved(reporter, admin, first)
        assert await history(auth_env) == 0
        async with auth_env.engine.begin() as db:
            await db.execute(update(AreaObservation).values(body=NOTE + " Altered."))
        assert await history(auth_env) == 1
        async with auth_env.engine.begin() as db:
            await db.execute(update(AreaObservation).values(body=NOTE))
            await db.execute(
                AreaObservationEvent.__table__.delete().where(AreaObservationEvent.sequence == 2)
            )
        assert await history(auth_env) == 1
        with pytest.raises(RuntimeError, match="Refusing to delete retained area"):
            await migrate(auth_env.database_url, "downgrade", "0030_visit_photo_access")
        assert item


async def test_nonempty_observation_history_restores_into_a_fresh_database(auth_env, monkeypatch):
    script = recovery_script()
    destination = auth_env.mailbox / "area-snapshot"
    destination.mkdir()

    def source(directory):
        for name in ("source.zip", "source-sha256.json", "configuration.env"):
            (directory / name).write_bytes(b"Synthetic source/config")
        return 1

    monkeypatch.setattr(script, "source_snapshot", source)
    url = make_url(auth_env.database_url.get_secret_value())
    environment = {
        **os.environ,
        "PGHOST": "127.0.0.1",
        "PGPORT": "15432",
        "PGUSER": url.username,
        "PGPASSWORD": url.password,
        "PGDATABASE": "dwellground_auth_test",
        "PGCONNECT_TIMEOUT": "5",
    }
    async with (
        auth_env.client(**ON) as reporter,
        auth_env.client(**ON) as admin,
        auth_env.client() as geo,
    ):
        _, _, first, _, _ = await people(auth_env, reporter, admin, geo)
        original = await approved(reporter, admin, first)
        changed = "The main road into the area was resurfaced after the last visit."
        await approved(reporter, admin, first, body=changed, replaces_id=original)
        await submit(admin, reporter, first, category="water", body=NOTE)
        settings = reporter._transport.app.state.settings
        before = await script.fingerprint(auth_env.engine)
        result = await script.backup_restore(
            settings,
            auth_env.engine,
            destination,
            environment,
            Path(r"C:\Program Files\PostgreSQL\18\bin"),
        )
        media_recovery.seal_snapshot(destination)
        media_recovery.verify_snapshot(destination)
        assert result["restored_tables"] == 100 and result["row_fingerprints_match"]
        assert result["restored_rows"] > 0
        assert await script.fingerprint(auth_env.engine) == before
        assert await history(auth_env) == 0
