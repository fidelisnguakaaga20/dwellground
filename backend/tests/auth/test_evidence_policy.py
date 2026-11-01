import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import permissions_for
from app.models.auth import AuthSession, User, UserRole
from app.models.evidence_policy import EvidencePolicyHead, EvidencePolicyRevision
from app.services import evidence_policy as policy
from tests.auth.support import csrf, migrate, post
from tests.auth.test_lifecycle import administrator
from tests.auth.test_property import ROOT, create, landlord, write

pytestmark = pytest.mark.integration
POLICY = "/api/v1/auth/evidence-policy"


def recorded_payload(**extra):
    now = datetime.now(UTC)
    return {
        "state": "recorded",
        "processing_reference": "SYNTH-PROCESSING-01",
        "verification_reference": "SYNTH-VERIFICATION-01",
        "access_reference": "SYNTH-ACCESS-01",
        "retention_reference": "SYNTH-RETENTION-01",
        "incident_reference": "SYNTH-INCIDENT-01",
        "underlying_approval_confirmed": True,
        "valid_from": (now - timedelta(minutes=1)).isoformat(),
        "valid_until": (now + timedelta(days=7)).isoformat(),
        "rules": [
            {
                "category": category,
                "raw_retention_days": 7,
                "outcome_retention_days": 30,
                "reviewer_roles": ["administrator", "property_verifier"],
                "access_seconds": 60,
            }
            for category in ("identity", "letting_authority", "visit_evidence", "photo_review")
        ],
        **extra,
    }


async def record(admin, values=None, expected=None):
    if expected is None:
        expected = (await admin.get(POLICY)).json()["version"]
    return await post(
        admin, "evidence-policy", {**(values or {"state": "draft"}), "expected_version": expected}
    )


async def test_private_unknown_status_owner_isolation_and_no_file_operations(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner, auth_env.client() as other:
        for path in (POLICY, POLICY + "/history"):
            assert (await admin.get(path)).status_code == 401
        await administrator(auth_env, admin, role="privileged_administrator")
        view = await admin.get(POLICY)
        assert view.status_code == 200 and view.headers["cache-control"] == "no-store, private"
        assert view.json()["version"] == 0 and view.json()["decision"] is None
        await landlord(auth_env, owner)
        await landlord(auth_env, other, email="another@example.com")
        parent = (await create(owner, private_address="Secret property address")).json()["id"]
        status = f"{ROOT}/{parent}/evidence-status"
        own = await owner.get(status)
        assert own.json()["policy_state"] == "unknown"
        assert not own.json()["intake_enabled"] and not own.json()["staff_file_access_enabled"]
        assert not own.json()["publication_eligible"]
        assert "Secret property address" not in own.text and "reference" not in own.text
        assert (await other.get(status)).status_code == 404
        assert (await admin.get(status)).status_code == 403
        assert (await owner.get(POLICY)).status_code == 403
        assert (await write(owner, f"/{parent}/evidence-status", {})).status_code == 405
        assert (await owner.get(f"{ROOT}/{parent}/evidence/files")).status_code == 404


async def test_recorded_withdrawn_replacement_history_never_enables_access(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner:
        await administrator(auth_env, admin, role="privileged_administrator")
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        draft = (await record(admin)).json()
        assert draft["decision"]["rules"] == []  # Unknown is not a zero retention period.
        for payload in (
            recorded_payload(),
            {"state": "withdrawn", "withdrawal_reason": "access_concern"},
            recorded_payload(),
        ):
            result = await record(admin, payload)
            assert result.status_code == 200
            assert (
                not result.json()["intake_enabled"]
                and not result.json()["staff_file_access_enabled"]
            )
            own = await owner.get(f"{ROOT}/{parent}/evidence-status")
            assert not own.json()["intake_enabled"] and not own.json()["staff_file_access_enabled"]
            assert (
                "SYNTH-" not in own.text
                and "retention_days" not in own.text
                and "admin@example.com" not in own.text
            )
        past = (await admin.get(POLICY + "/history")).json()
        assert [row["version"] for row in past["items"]] == [4, 3, 2, 1]
        assert past["items"][1]["decision"]["withdrawal_reason"] == "access_concern"
        assert "actor_user_id" not in result.text and "digest" not in result.text


@pytest.mark.parametrize(
    "role",
    ["administrator", "property_verifier", "field_reporter", "founder_private"],
)
async def test_policy_permission_is_not_inherited_by_other_staff(auth_env, role):
    assert "evidence_policy:manage" not in permissions_for([role])
    async with auth_env.client() as staff:
        await administrator(auth_env, staff, role=role)
        assert (await staff.get(POLICY)).status_code == 403
        assert (await staff.get(POLICY + "/history")).status_code == 403
        assert (await record(staff, expected=0)).status_code == 403


async def test_mixed_roles_changed_roles_missing_mfa_and_disabled_sessions_fail_closed(auth_env):
    assert "evidence_policy:manage" not in permissions_for(["research_analyst"])
    assert "evidence_policy:manage" not in permissions_for(
        ["privileged_administrator", "administrator"]
    )
    assert "evidence_policy:manage" not in permissions_for(
        ["privileged_administrator", "founder_private"]
    )
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        async with auth_env.engine.begin() as db:
            await db.execute(update(AuthSession).values(mfa_authenticated_at=None))
        assert (await admin.get(POLICY)).status_code == 401
        assert (await record(admin, expected=0)).status_code == 401
    async with auth_env.client() as second:
        await administrator(
            auth_env, second, email="second-admin@example.com", role="privileged_administrator"
        )
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(User)
                .where(User.email == "second-admin@example.com")
                .values(status="suspended")
            )
        assert (await second.get(POLICY)).status_code == 401
    async with auth_env.client() as third:
        await administrator(
            auth_env, third, email="third-admin@example.com", role="privileged_administrator"
        )
        async with auth_env.engine.begin() as db:
            subject = await db.scalar(
                select(User.id).where(User.email == "third-admin@example.com")
            )
            await db.execute(
                UserRole.__table__.insert().values(user_id=subject, role="administrator")
            )
        assert (await third.get(POLICY)).status_code == 401


async def test_csrf_origin_quota_and_lost_ack_cannot_duplicate_history(auth_env):
    async with auth_env.client(auth_admin_mutation_limit=2) as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        payload = {"state": "draft", "expected_version": 0}
        assert (await admin.post(POLICY, json=payload)).status_code == 403
        token = await csrf(admin)
        assert (
            await admin.post(
                POLICY,
                json=payload,
                headers={"Origin": "https://evil.invalid", "X-CSRF-Token": token},
            )
        ).status_code == 403
        assert (await record(admin, expected=0)).status_code == 200
        assert (await record(admin, expected=0)).status_code == 409
        assert (await record(admin, expected=1)).status_code == 429
        assert (await admin.get(POLICY)).json()["version"] == 1


async def test_strict_bounded_inputs_and_incomplete_recorded_contract_are_rejected(auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        for patch in (
            {"state": "approved"},
            {"expected_version": True},
            {"extra": "PRIVATE_DOCUMENT"},
            {"access_reference": "https://example.com/secret"},
            {"retention_reference": "person@example.com"},
            {"underlying_approval_confirmed": "yes"},
            {"valid_from": "2030-01-01T10:00:00"},
            {"withdrawal_reason": "access_concern"},
            {"rules": [{"category": "identity", "raw_retention_days": 0}]},
            {"rules": [{"category": "identity", "access_seconds": 301}]},
            {"rules": [{"category": "identity", "reviewer_roles": ["founder_private"]}]},
            {
                "rules": [
                    {"category": "identity", "reviewer_roles": ["administrator", "administrator"]}
                ]
            },
            {"rules": [{"category": "identity"}, {"category": "identity"}]},
        ):
            result = await post(
                admin, "evidence-policy", {"state": "draft", "expected_version": 0, **patch}
            )
            assert result.status_code == 422 and "PRIVATE_DOCUMENT" not in result.text
        complete = recorded_payload()
        for key in (
            "processing_reference",
            "verification_reference",
            "access_reference",
            "retention_reference",
            "incident_reference",
            "valid_from",
            "valid_until",
        ):
            assert (await record(admin, {**complete, key: None}, expected=0)).status_code == 422
        for changed in (
            {"rules": complete["rules"][:-1]},
            {"underlying_approval_confirmed": False},
            {"rules": [{**rule, "raw_retention_days": None} for rule in complete["rules"]]},
        ):
            assert (await record(admin, {**complete, **changed}, expected=0)).status_code == 422
        assert (
            await record(
                admin, {"state": "withdrawn", "withdrawal_reason": "access_concern"}, expected=0
            )
        ).status_code == 409
        assert (await admin.get(POLICY)).json()["version"] == 0


async def test_exact_expiry_and_post_wait_deadline_rechecks(auth_env, monkeypatch):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        payload = recorded_payload()
        start, end = (
            datetime.fromisoformat(payload["valid_from"]),
            datetime.fromisoformat(payload["valid_until"]),
        )
        assert (await record(admin, payload)).status_code == 200
        for now, state in (
            (start - timedelta(microseconds=1), "scheduled"),
            (start, "recorded"),
            (end, "expired"),
        ):
            monkeypatch.setattr(policy, "utc_now", lambda now=now: now)
            view = (await admin.get(POLICY)).json()
            assert view["effective_state"] == state and not view["staff_file_access_enabled"]
        assert (await record(admin, payload, expected=1)).status_code == 422
        original = policy.current

        async def delayed(db):
            row = await original(db)
            monkeypatch.setattr(policy, "utc_now", lambda: end)
            return row

        monkeypatch.setattr(policy, "utc_now", lambda: start)
        monkeypatch.setattr(policy, "current", delayed)
        assert (await record(admin, payload, expected=1)).status_code == 422


async def test_independent_admin_writers_serialize_initial_revision(auth_env):
    async with auth_env.client() as first, auth_env.client() as second:
        await administrator(auth_env, first, role="privileged_administrator")
        await administrator(
            auth_env, second, email="second@example.com", role="privileged_administrator"
        )
        results = await asyncio.gather(record(first, expected=0), record(second, expected=0))
        assert sorted(response.status_code for response in results) == [200, 409]
        assert (await first.get(POLICY)).json()["version"] == 1
        async with AsyncSession(auth_env.engine) as db:
            assert await policy.history_findings(db) == 0


async def test_shared_reader_retains_revision_until_transaction_releases(auth_env, monkeypatch):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        reached = asyncio.Event()
        original = policy.lock

        async def observed(database, *, shared):
            if not shared:
                reached.set()
            await original(database, shared=shared)

        monkeypatch.setattr(policy, "lock", observed)
        task = None
        try:
            async with AsyncSession(auth_env.engine) as reader, reader.begin():
                assert await policy.current(reader) is None
                task = asyncio.create_task(record(admin, expected=0))
                await asyncio.wait_for(reached.wait(), timeout=5)
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(asyncio.shield(task), timeout=0.1)
                assert await policy.current(reader) is None
            assert (await asyncio.wait_for(task, timeout=5)).status_code == 200
        finally:
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


async def test_precommit_failure_rolls_back_revision_and_never_exposes_diagnostics(
    auth_env, monkeypatch
):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await record(admin, expected=0)).status_code == 200

        def fail(*args, **kwargs):
            raise SQLAlchemyError("PRIVATE_EVIDENCE_DIAGNOSTIC")

        with monkeypatch.context() as scope:
            scope.setattr(policy, "detail", fail)
            result = await record(admin, recorded_payload(), expected=1)
            assert result.status_code == 503 and "PRIVATE_EVIDENCE_DIAGNOSTIC" not in result.text
        assert (await admin.get(POLICY)).json()["version"] == 1
        async with AsyncSession(auth_env.engine) as db:
            assert await policy.history_findings(db) == 0
            assert len(await policy.checked_history(db)) == 1
        assert (await record(admin, recorded_payload(), expected=1)).json()["version"] == 2


async def test_older_tampered_history_blocks_reads_writes_and_owner_status(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner:
        await administrator(auth_env, admin, role="privileged_administrator")
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        for version in range(3):
            assert (await record(admin, expected=version)).status_code == 200
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(EvidencePolicyRevision)
                .where(EvidencePolicyRevision.version == 1)
                .values(content={"state": "draft", "access_reference": "TAMPERED-REFERENCE"})
            )
        assert (await admin.get(POLICY)).status_code == 409
        assert (await admin.get(POLICY + "/history")).status_code == 409
        assert (await record(admin, expected=3)).status_code == 409
        assert (await owner.get(f"{ROOT}/{parent}/evidence-status")).status_code == 409
        async with AsyncSession(auth_env.engine) as db:
            assert await policy.history_findings(db) == 1


async def test_missing_head_is_corruption_not_new_empty_registry(auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await record(admin)).status_code == 200
        async with auth_env.engine.begin() as db:
            await db.execute(delete(EvidencePolicyHead))
        assert (await admin.get(POLICY)).status_code == 409
        assert (await record(admin, expected=0)).status_code == 409


async def test_history_pagination_utc_and_database_constraints(auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        for version in range(21):
            assert (
                await record(
                    admin,
                    {
                        "state": "draft",
                        "valid_from": "2030-01-01T10:00:00+01:00",
                        "valid_until": "2030-01-02T10:00:00+01:00",
                    },
                    expected=version,
                )
            ).status_code == 200
        first = (await admin.get(POLICY + "/history")).json()
        last = (await admin.get(POLICY + "/history?page=2")).json()
        assert len(first["items"]) == 20 and first["has_more"]
        assert [row["version"] for row in last["items"]] == [1] and not last["has_more"]
        assert (await admin.get(POLICY + "/history?page=51")).status_code == 422
        async with auth_env.engine.begin() as db:
            content = await db.scalar(
                select(EvidencePolicyRevision.content).where(EvidencePolicyRevision.version == 1)
            )
            assert content["valid_from"] == "2030-01-01T09:00:00Z"
            for patch in ({"previous_version": None}, {"content": []}, {"digest": "x" * 64}):
                with pytest.raises(IntegrityError):
                    async with db.begin_nested():
                        await db.execute(
                            update(EvidencePolicyRevision)
                            .where(EvidencePolicyRevision.version == 2)
                            .values(**patch)
                        )


async def test_migration_roundtrip_drift_and_nonempty_downgrade_refusal(auth_env):
    await migrate(auth_env.database_url, "downgrade", "0019_pilot_decisions")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await record(admin)).status_code == 200
        with pytest.raises(
            RuntimeError, match="Refusing to discard retained evidence policy history"
        ):
            await migrate(auth_env.database_url, "downgrade", "0019_pilot_decisions")
        assert (await admin.get(POLICY)).json()["version"] == 1
