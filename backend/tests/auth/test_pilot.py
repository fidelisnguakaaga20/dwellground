import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import permissions_for
from app.models.auth import AuthSession, User
from app.models.pilot import PilotHead, PilotRevision
from app.services import pilot
from tests.auth.support import csrf, migrate, post
from tests.auth.test_assignment import assign, cancel, respond
from tests.auth.test_assignment import prepare as prepare_assignment
from tests.auth.test_geography import add, choose, tree
from tests.auth.test_lifecycle import administrator
from tests.auth.test_property import ROOT, create, landlord
from tests.auth.test_rejection import reject
from tests.auth.test_review import act, prepare_review, read_review
from tests.auth.test_triage import correct

pytestmark = pytest.mark.integration
PILOT = "/api/v1/auth/pilot"


def approved_payload(region, areas, **extra):
    now = datetime.now(UTC)
    return {
        "state": "approved",
        "region_id": region,
        "neighborhood_ids": areas,
        "property_types": ["flat"],
        "information_categories": ["water", "road_access"],
        "coverage_reference": "SYNTH-COVERAGE-01",
        "verification_reference": "SYNTH-VERIFY-01",
        "responsibility_reference": "SYNTH-ROLES-01",
        "privacy_reference": "SYNTH-PRIVACY-01",
        "fct_confirmed": True,
        "operating_decision_confirmed": True,
        "valid_from": (now - timedelta(minutes=1)).isoformat(),
        "valid_until": (now + timedelta(days=7)).isoformat(),
        **extra,
    }


async def setup_registry(auth_env, admin):
    await administrator(auth_env, admin, role="privileged_administrator")
    country, region, first, estate = await tree(admin)
    second = (await add(admin, "neighborhood", region, "Synthetic Second Area")).json()["id"]
    return country, region, first, second, estate


async def record(admin, values=None, expected=None):
    if expected is None:
        expected = (await admin.get(PILOT)).json()["version"]
    return await post(
        admin, "pilot", {**(values or {"state": "draft"}), "expected_version": expected}
    )


async def coverage(owner, parent):
    return await owner.get(f"{ROOT}/{parent}/coverage")


async def test_empty_registry_private_unknown_and_no_publication(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner:
        await administrator(auth_env, admin, role="privileged_administrator")
        response = await admin.get(PILOT)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        assert response.json()["version"] == 0 and response.json()["decision"] is None
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        view = (await coverage(owner, parent)).json()
        assert view["reason"] == "unknown" and not view["supported"]
        assert not view["publication_eligible"]


async def test_revision_history_withdrawal_reapproval_and_owner_redaction(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner:
        _, region, first, second, estate = await setup_registry(auth_env, admin)
        await landlord(auth_env, owner)
        parent = (
            await create(owner, property_type="flat", private_address="Hidden owner address")
        ).json()["id"]
        assert (await choose(owner, parent, first)).status_code == 200
        assert (await record(admin)).json()["version"] == 1
        payload = approved_payload(region, [second, first])
        result = await record(admin, payload)
        assert result.status_code == 200 and result.json()["version"] == 2
        for forbidden in ("actor_user_id", "digest", "Hidden owner address", "owner@example.com"):
            assert forbidden not in result.text
        ready = await coverage(owner, parent)
        assert ready.json()["supported"] and not ready.json()["publication_eligible"]
        review = await read_review(owner, parent)
        assert (
            next(c for c in review["publication_checks"] if c["key"] == "coverage")["status"]
            == "complete"
        )
        assert not review["publication_eligible"]
        for forbidden in ("SYNTH-", "region_id", "neighborhood_ids", "admin@example.com"):
            assert forbidden not in ready.text
        assert (await choose(owner, parent, estate)).status_code == 200
        assert (await coverage(owner, parent)).json()["reason"] == "outside_coverage"
        assert (await record(admin, {**payload, "include_localities": True})).status_code == 200
        assert (await coverage(owner, parent)).json()["supported"]
        assert (
            await record(
                admin, {**payload, "state": "withdrawn", "withdrawal_reason": "policy_change"}
            )
        ).json()["version"] == 4
        assert (await coverage(owner, parent)).json()["reason"] == "withdrawn"
        assert (await record(admin, payload)).json()["version"] == 5
        assert not (await coverage(owner, parent)).json()[
            "supported"
        ]  # localities not implicitly included
        history = await admin.get(PILOT + "/history")
        assert [item["version"] for item in history.json()["items"]] == [5, 4, 3, 2, 1]
        async with AsyncSession(auth_env.engine) as db:
            assert await pilot.history_findings(db) == 0


@pytest.mark.parametrize(
    "role", ["administrator", "property_verifier", "field_reporter", "founder_private"]
)
async def test_non_privileged_roles_cannot_manage(role, auth_env):
    async with auth_env.client() as client:
        await administrator(auth_env, client, role=role)
        assert (await client.get(PILOT)).status_code == 403
        assert (await client.get(PILOT + "/history")).status_code == 403
        assert (await record(client, expected=0)).status_code == 403
    assert "pilot:manage" not in permissions_for(["privileged_administrator", "tenant"])
    assert "pilot:manage" not in permissions_for(["privileged_administrator", "administrator"])


async def test_anonymous_owner_missing_mfa_and_cross_owner_denied(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner, auth_env.client() as other:
        assert (await admin.get(PILOT)).status_code == 401
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        assert (await owner.get(PILOT)).status_code == 403
        assert (await record(owner, expected=0)).status_code == 403
        await landlord(auth_env, other, "other@example.com")
        assert (await coverage(other, parent)).status_code == 404
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await coverage(admin, parent)).status_code == 403
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(AuthSession)
                .where(
                    AuthSession.user_id
                    == select(User.id).where(User.email == "admin@example.com").scalar_subquery()
                )
                .values(mfa_authenticated_at=None)
            )
        assert (await admin.get(PILOT)).status_code == 401
        assert (await record(admin, expected=0)).status_code == 401


@pytest.mark.parametrize(
    "patch",
    [
        {"state": "published"},
        {"expected_version": True},
        {"extra": "not allowed"},
        {"coverage_reference": "https://example.com/private"},
        {"privacy_reference": "name@example.com"},
        {"visit_days": 91},
        {"identity_days": 181},
        {"authority_days": 0},
        {"include_localities": "yes"},
        {"withdrawal_reason": "policy_change"},
        {"property_types": ["flat", "flat"]},
        {"information_categories": ["safety_score"]},
        {"valid_from": "2026-10-29T12:00:00"},
    ],
)
async def test_strict_metadata_inputs(patch, auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        result = await record(
            admin, {"state": "draft", **patch}, expected=patch.get("expected_version", 0)
        )
        assert result.status_code == 422
        assert (await admin.get(PILOT)).json()["version"] == 0


async def test_approval_requires_complete_decisions_valid_hierarchy_and_dates(auth_env):
    async with auth_env.client() as admin:
        country, region, first, second, estate = await setup_registry(auth_env, admin)
        payload = approved_payload(region, [first, second])
        for patch in (
            {"neighborhood_ids": [first]},
            {"neighborhood_ids": [first, first]},
            {"neighborhood_ids": [first, second, estate]},
            {"region_id": country},
            {"neighborhood_ids": [first, estate]},
            {"neighborhood_ids": [first, str(uuid.uuid4())]},
            {"privacy_reference": None},
            {"operating_decision_confirmed": False},
            {"fct_confirmed": False},
            {"property_types": []},
            {"information_categories": []},
            {"valid_until": payload["valid_from"]},
            {"valid_from": "2020-01-01T00:00:00Z", "valid_until": "2020-01-02T00:00:00Z"},
        ):
            assert (await record(admin, {**payload, **patch}, expected=0)).status_code == 422
        other_region = (await add(admin, "region", country, "Synthetic Other Region")).json()["id"]
        other = (await add(admin, "neighborhood", other_region, "Synthetic Outside Area")).json()[
            "id"
        ]
        assert (
            await record(admin, {**payload, "neighborhood_ids": [first, other]}, expected=0)
        ).status_code == 422
        assert (await record(admin, payload, expected=0)).status_code == 200


async def test_csrf_origin_limits_stale_writes_and_lost_ack_no_replay(auth_env):
    async with auth_env.client(auth_admin_mutation_limit=2) as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (
            await admin.post(PILOT, json={"state": "draft", "expected_version": 0})
        ).status_code == 403
        token = await csrf(admin)
        assert (
            await admin.post(
                PILOT,
                json={"state": "draft", "expected_version": 0},
                headers={"Origin": "https://evil.invalid", "X-CSRF-Token": token},
            )
        ).status_code == 403
        assert (await record(admin, expected=0)).status_code == 200
        assert (await record(admin, expected=0)).status_code == 409
        assert (await record(admin, expected=1)).status_code == 429
        assert (await admin.get(PILOT)).json()["version"] == 1


async def test_effective_date_and_exact_expiry_on_reads_even_without_worker(auth_env, monkeypatch):
    async with auth_env.client() as admin, auth_env.client() as owner:
        _, region, first, second, _ = await setup_registry(auth_env, admin)
        payload = approved_payload(region, [first, second])
        assert (await record(admin, payload)).status_code == 200
        await landlord(auth_env, owner)
        parent = (await create(owner, property_type="flat")).json()["id"]
        assert (await choose(owner, parent, first)).status_code == 200
        start = datetime.fromisoformat(payload["valid_from"])
        end = datetime.fromisoformat(payload["valid_until"])
        monkeypatch.setattr(pilot, "utc_now", lambda: start - timedelta(microseconds=1))
        assert (await coverage(owner, parent)).json()["reason"] == "scheduled"
        monkeypatch.setattr(pilot, "utc_now", lambda: start)
        assert (await coverage(owner, parent)).json()["supported"]
        monkeypatch.setattr(pilot, "utc_now", lambda: end)
        assert (await coverage(owner, parent)).json()["reason"] == "expired"
        assert (await admin.get(PILOT)).json()["effective_state"] == "expired"
        assert (await record(admin, payload)).status_code == 422


async def test_global_revisions_invalidate_submissions_but_never_reopen_rejection(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner, auth_env.client() as triage:
        await administrator(auth_env, admin, role="privileged_administrator")
        _, parent = await prepare_review(auth_env, owner)
        assert (await act(owner, parent)).status_code == 200
        original = await read_review(owner, parent)
        assert (await record(admin)).status_code == 200
        changed = await read_review(owner, parent)
        assert changed["context_digest"] != original["context_digest"]
        assert changed["effective_state"] == "draft" and changed["reason"] == "changed"
        assert (await act(owner, parent)).status_code == 200
        await administrator(auth_env, triage, "triage@example.com")
        assert (await reject(triage, parent)).status_code == 200
        assert (await record(admin)).status_code == 200
        after = await read_review(owner, parent)
        assert after["effective_state"] == "rejected" and after["rejection"] is not None
        assert (await act(owner, parent)).status_code == 200
        assert not (await read_review(owner, parent))["publication_eligible"]


async def test_concurrent_first_writes_serialize_and_audit_failure_rolls_back(
    auth_env, monkeypatch
):
    async with auth_env.client() as first, auth_env.client() as second:
        await administrator(auth_env, first, "first@example.com", "privileged_administrator")
        await administrator(auth_env, second, "second@example.com", "privileged_administrator")
        results = await asyncio.gather(record(first, expected=0), record(second, expected=0))
        assert sorted(result.status_code for result in results) == [200, 409]
        original = AsyncSession.flush

        async def broken_flush(db, *args, **kwargs):
            if any(isinstance(item, PilotRevision) for item in db.new):
                raise SQLAlchemyError("Synthetic pilot audit failure")
            return await original(db, *args, **kwargs)

        monkeypatch.setattr(AsyncSession, "flush", broken_flush)
        assert (await record(first, expected=1)).status_code == 503
        monkeypatch.setattr(AsyncSession, "flush", original)
        assert (await first.get(PILOT)).json()["version"] == 1
        async with AsyncSession(auth_env.engine) as db:
            assert await pilot.history_findings(db) == 0


async def test_nonempty_downgrade_refused_empty_roundtrip_and_drift(auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await record(admin)).status_code == 200
        with pytest.raises(RuntimeError, match="Refusing to discard"):
            await migrate(auth_env.database_url, "downgrade", "0018_preliminary_rejection")
        async with auth_env.engine.begin() as db:
            await db.execute(delete(PilotHead))
            await db.execute(delete(PilotRevision))
        await migrate(auth_env.database_url, "downgrade", "0018_preliminary_rejection")
        await migrate(auth_env.database_url, "upgrade", "head")
        await migrate(auth_env.database_url, "check")


async def test_history_tamper_and_rewound_head_fail_closed(auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await record(admin)).status_code == 200
        assert (await record(admin)).status_code == 200
        async with auth_env.engine.begin() as db:
            await db.execute(update(PilotHead).values(version=1))
        assert (await admin.get(PILOT)).status_code == 409
        async with AsyncSession(auth_env.engine) as db:
            assert await pilot.history_findings(db) == 1
        async with auth_env.engine.begin() as db:
            await db.execute(update(PilotHead).values(version=2))
            await db.execute(
                update(PilotRevision).where(PilotRevision.version == 2).values(digest="0" * 64)
            )
        assert (await admin.get(PILOT)).status_code == 409
        async with AsyncSession(auth_env.engine) as db:
            assert await pilot.history_findings(db) == 1
        async with auth_env.engine.begin() as db:
            with pytest.raises(IntegrityError):
                async with db.begin_nested():
                    await db.execute(update(PilotHead).values(id=2))


async def test_shared_read_lock_serializes_global_decision_against_owner_review(
    auth_env, monkeypatch
):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await record(admin)).status_code == 200
        attempted = asyncio.Event()
        original = pilot.lock

        async def notified(db, *, shared):
            if not shared:
                attempted.set()
            return await original(db, shared=shared)

        monkeypatch.setattr(pilot, "lock", notified)
        async with AsyncSession(auth_env.engine) as db, db.begin():
            assert (await pilot.current(db)).version == 1
            task = asyncio.create_task(record(admin, expected=1))
            await asyncio.wait_for(attempted.wait(), 10)
            assert not task.done()
        assert (await asyncio.wait_for(task, 10)).json()["version"] == 2


async def test_expiry_during_awaited_validation_cannot_record_an_approval(auth_env, monkeypatch):
    async with auth_env.client() as admin:
        _, region, first, second, _ = await setup_registry(auth_env, admin)
        assert (await record(admin)).status_code == 200
        payload = approved_payload(region, [first, second])
        original = pilot.validate_places

        async def crossing(db, decision):
            await original(db, decision)
            if decision.state == "approved":
                monkeypatch.setattr(
                    pilot, "utc_now", lambda: datetime.fromisoformat(payload["valid_until"])
                )

        monkeypatch.setattr(pilot, "validate_places", crossing)
        assert (await record(admin, payload)).status_code == 422
        assert (await admin.get(PILOT)).json()["version"] == 1


async def test_policy_change_keeps_corrections_and_assignments_historical(auth_env):
    async with (
        auth_env.client() as admin,
        auth_env.client() as owner,
        auth_env.client() as verifier,
        auth_env.client() as operator,
    ):
        parent, verifier_id = await prepare_assignment(auth_env, owner, admin, verifier)
        assert (await assign(admin, parent, verifier_id)).status_code == 200
        duty = (await verifier.get(f"/api/v1/auth/verification-assignments/{parent}")).json()
        assert (await correct(admin, parent)).status_code == 200
        correction = (await read_review(owner, parent))["change_request"]
        await administrator(auth_env, operator, "operator@example.com", "privileged_administrator")
        assert (await record(operator)).status_code == 200
        assert (await respond(verifier, parent, duty)).status_code == 409
        revised = await read_review(owner, parent)
        assert revised["reason"] == "changed" and revised["change_request"] == correction
        assert (await cancel(admin, parent)).status_code == 200
        assert (await act(owner, parent)).status_code == 200
        assert (await record(operator)).status_code == 200
        assert (await respond(verifier, parent, duty)).status_code == 409


async def test_history_pagination_and_live_staff_status_checks(auth_env):
    async with auth_env.client(auth_admin_mutation_limit=100) as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        for version in range(21):
            assert (await record(admin, expected=version)).status_code == 200
        first = (await admin.get(PILOT + "/history")).json()
        last = (await admin.get(PILOT + "/history?page=2")).json()
        assert len(first["items"]) == 20 and first["has_more"]
        assert [item["version"] for item in last["items"]] == [1] and not last["has_more"]
        assert (await admin.get(PILOT + "/history?page=0")).status_code == 422
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(User).where(User.email == "admin@example.com").values(status="suspended")
            )
        assert (await admin.get(PILOT)).status_code == 401
        assert (await record(admin, expected=21)).status_code == 401


async def test_database_rejects_null_predecessor_and_partial_area_dependencies(auth_env):
    async with auth_env.client() as admin:
        _, region, first, second, _ = await setup_registry(auth_env, admin)
        assert (await record(admin)).status_code == 200
        assert (await record(admin, approved_payload(region, [first, second]))).status_code == 200
        async with auth_env.engine.begin() as db:
            for changed in (
                {"previous_version": None},
                {"first_area_id": None},
                {"region_id": None},
            ):
                with pytest.raises(IntegrityError):
                    async with db.begin_nested():
                        await db.execute(
                            update(PilotRevision)
                            .where(PilotRevision.version == 2)
                            .values(**changed)
                        )
        assert (await admin.get(PILOT)).json()["version"] == 2
        async with AsyncSession(auth_env.engine) as db:
            assert await pilot.history_findings(db) == 0


async def test_offset_decision_dates_persist_in_utc(auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        result = await record(
            admin,
            {
                "state": "draft",
                "valid_from": "2030-01-01T10:00:00+01:00",
                "valid_until": "2030-01-02T10:00:00+01:00",
            },
        )
        assert result.status_code == 200
        async with AsyncSession(auth_env.engine) as db:
            row = await db.get(PilotRevision, 1)
            assert row.content["valid_from"] == "2030-01-01T09:00:00Z"
            assert row.content["valid_until"] == "2030-01-02T09:00:00Z"
