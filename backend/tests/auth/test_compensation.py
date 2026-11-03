import asyncio
import uuid

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import permissions_for
from app.models.compensation import VerificationCompensationEvent
from app.services import compensation
from app.services import verification_finding as findings
from tests.auth.support import csrf, migrate, post
from tests.auth.test_assignment import cancel
from tests.auth.test_finding_review import decide, submitted
from tests.auth.test_lifecycle import administrator
from tests.auth.test_verification_finding import OPTIONS, prepare

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth/verification-compensation"


async def view(client, parent):
    response = await client.get(f"{ROOT}/{parent}")
    assert response.status_code == 200, response.status_code
    return response.json()


async def act(client, parent, step, current=None, **extra):
    current = current or await view(client, parent)
    row = current["items"][0]
    return await post(
        client,
        f"verification-compensation/{parent}/{row['assignment_version']}/act",
        {"expected_version": row["version"], "action": step, **extra},
    )


async def accept_all(admin, verifier, parent, categories=findings.CATEGORIES):
    for category in categories:
        await submitted(verifier, parent, category)
        assert (await decide(admin, parent, category)).status_code == 200


async def actions(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        return list(
            (
                await db.scalars(
                    select(VerificationCompensationEvent.action).order_by(
                        VerificationCompensationEvent.version
                    )
                )
            ).all()
        )


async def recovery(auth_env):
    async with AsyncSession(auth_env.engine) as db:
        return await compensation.recovery_findings(db)


def test_compensation_capability_is_sole_role_staff_only():
    for roles in (["administrator"], ["property_verifier"]):
        assert "verification_compensation:access" in permissions_for(roles)
    for roles in (
        ["privileged_administrator"],
        ["administrator", "property_verifier"],
        ["field_reporter"],
        ["landlord"],
        ["tenant"],
        ["founder_private"],
    ):
        assert "verification_compensation:access" not in permissions_for(roles)


async def test_agree_acknowledge_approve_after_all_reviews_and_record_payment(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
        auth_env.client(**OPTIONS) as guest,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await guest.get(f"{ROOT}/{parent}")).status_code == 401
        assert (await owner.get(f"{ROOT}/{parent}")).status_code == 403
        assert (await admin.get(f"{ROOT}/{uuid.uuid4()}")).status_code == 404
        # The verifier sees nothing until an amount is agreed.
        assert (await view(verifier, parent))["items"] == []
        opened = await view(admin, parent)
        assert opened["role"] == "administrator" and not opened["real_payments_enabled"]
        assert not opened["publication_eligible"]
        row = opened["items"][0]
        assert row["state"] == "not_agreed" and row["can_agree"] and row["duty_current"]
        assert (await act(admin, parent, "agree")).status_code == 422
        assert (await act(admin, parent, "agree", amount_naira=0)).status_code == 422
        assert (await act(admin, parent, "agree", amount_naira=1_000_001)).status_code == 422
        assert (await act(admin, parent, "approve", amount_naira=5)).status_code == 422
        agreed = await act(admin, parent, "agree", amount_naira=15000)
        assert agreed.status_code == 200, agreed.status_code
        row = agreed.json()["items"][0]
        assert row["state"] == "agreed" and row["amount_kobo"] == 1_500_000
        assert row["currency"] == "NGN" and not row["can_approve"]
        assert (await act(admin, parent, "agree", amount_naira=15000)).status_code == 409
        assert (await act(admin, parent, "acknowledge")).status_code == 409
        mine = await view(verifier, parent)
        assert mine["role"] == "verifier" and mine["items"][0]["can_acknowledge"]
        assert not mine["items"][0]["can_approve"] and not mine["items"][0]["can_withhold"]
        assert (await act(verifier, parent, "approve")).status_code == 409
        assert (await act(verifier, parent, "acknowledge")).status_code == 200
        # Approval waits until every check has an accepted finding under this duty.
        await accept_all(admin, verifier, parent, findings.CATEGORIES[:3])
        await submitted(verifier, parent, "property_visit")
        assert (
            await decide(admin, parent, "property_visit", "return", return_reason="source_unclear")
        ).status_code == 200
        waiting = (await view(admin, parent))["items"][0]
        assert waiting["reviewed_checks"] == 3 and not waiting["can_approve"]
        assert (await act(admin, parent, "approve")).status_code == 409
        await accept_all(admin, verifier, parent, ("property_visit",))
        ready = (await view(admin, parent))["items"][0]
        assert ready["reviewed_checks"] == 4 and ready["can_approve"]
        assert (await act(admin, parent, "approve")).status_code == 200
        assert (await act(admin, parent, "pay")).status_code == 422
        assert (await act(admin, parent, "pay", payment_reference="bad ref")).status_code == 422
        paid = await act(admin, parent, "pay", payment_reference="TRF-2026-0001")
        assert paid.status_code == 200, paid.status_code
        row = paid.json()["items"][0]
        assert row["state"] == "paid" and row["payment_reference"] == "TRF-2026-0001"
        assert not any(row[key] for key in row if key.startswith("can_"))
        assert (await view(verifier, parent))["items"][0]["state"] == "paid"
        assert "example.com" not in str(paid.json()) and "verifier_id" not in str(paid.json())
        assert await actions(auth_env) == ["agreed", "acknowledged", "approved", "paid"]
        assert await recovery(auth_env) == 0
        # Payment never changes findings or their review results.
        assert all(
            row["review_result"] == "accepted"
            for row in (await admin.get(f"/api/v1/auth/finding-reviews/{parent}")).json()["items"]
        )


async def test_withholding_is_final_and_needs_a_reason(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await act(admin, parent, "agree", amount_naira=5000)).status_code == 200
        assert (await act(admin, parent, "withhold")).status_code == 422
        assert (await act(admin, parent, "withhold", withhold_reason="other")).status_code == 422
        stale = await view(admin, parent)
        assert (await act(verifier, parent, "acknowledge")).status_code == 200
        assert (
            await act(admin, parent, "withhold", stale, withhold_reason="incomplete_work")
        ).status_code == 409
        withheld = await act(admin, parent, "withhold", withhold_reason="fabricated_evidence")
        assert withheld.status_code == 200
        row = withheld.json()["items"][0]
        assert row["state"] == "withheld" and row["withhold_reason"] == "fabricated_evidence"
        for step, extra in (
            ("approve", {}),
            ("pay", {"payment_reference": "TRF-123456"}),
            ("withhold", {"withhold_reason": "duplicate_submission"}),
        ):
            assert (await act(admin, parent, step, **extra)).status_code == 409
        assert await actions(auth_env) == ["agreed", "acknowledged", "withheld"]
        assert await recovery(auth_env) == 0


async def test_only_the_assigning_administrator_and_current_duty(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
        auth_env.client(**OPTIONS) as other,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        await administrator(auth_env, other, "other-payer@example.com", "administrator")
        assert (await other.get(f"{ROOT}/{parent}")).status_code == 404
        current = await view(admin, parent)
        assert (await act(other, parent, "agree", current, amount_naira=100)).status_code == 404
        assert (await cancel(admin, parent)).status_code == 200
        # A cancelled duty can no longer receive a new agreement.
        assert (await admin.get(f"{ROOT}/{parent}")).json()["items"] == []
        assert (await act(admin, parent, "agree", current, amount_naira=100)).status_code == 409
        assert await actions(auth_env) == []


async def test_cancelled_duty_keeps_its_agreement_and_can_be_withheld(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await act(admin, parent, "agree", amount_naira=2500)).status_code == 200
        await accept_all(admin, verifier, parent, ("identity",))
        assert (await cancel(admin, parent)).status_code == 200
        row = (await view(admin, parent))["items"][0]
        assert row["state"] == "agreed" and not row["duty_current"]
        assert row["reviewed_checks"] == 1 and row["amount_kobo"] == 250_000
        assert (await act(verifier, parent, "acknowledge")).status_code == 200
        assert not (await view(admin, parent))["items"][0]["can_approve"]
        assert (
            await act(admin, parent, "withhold", withhold_reason="duty_cancelled")
        ).status_code == 200
        assert await recovery(auth_env) == 0


async def test_tampered_compensation_blocks_reads_and_recovery(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await act(admin, parent, "agree", amount_naira=3000)).status_code == 200
        async with auth_env.engine.begin() as db:
            await db.execute(update(VerificationCompensationEvent).values(amount_kobo=9_000_000))
        assert (await admin.get(f"{ROOT}/{parent}")).status_code == 503
        assert (await verifier.get(f"{ROOT}/{parent}")).status_code == 503
        assert await recovery(auth_env) == 1


async def test_concurrent_agreements_have_one_winner(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        current = await view(admin, parent)
        version = current["items"][0]["assignment_version"]
        token = await csrf(admin)
        responses = await asyncio.wait_for(
            asyncio.gather(
                *(
                    admin.post(
                        f"{ROOT}/{parent}/{version}/act",
                        json={"expected_version": 0, "action": "agree", "amount_naira": amount},
                        headers={"X-CSRF-Token": token},
                    )
                    for amount in (1000, 2000)
                )
            ),
            60,
        )
        assert sorted(row.status_code for row in responses) == [200, 409]
        assert await actions(auth_env) == ["agreed"]
        assert await recovery(auth_env) == 0


async def test_normal_mode_is_disabled(auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, "normal-payer@example.com", "administrator")
        assert (await admin.get(f"{ROOT}/{uuid.uuid4()}")).status_code == 503


async def test_downgrade_refuses_retained_compensation_history(auth_env):
    async with (
        auth_env.client(**OPTIONS) as owner,
        auth_env.client(**OPTIONS) as admin,
        auth_env.client(**OPTIONS) as verifier,
    ):
        parent = await prepare(auth_env, owner, admin, verifier)
        assert (await act(admin, parent, "agree", amount_naira=1000)).status_code == 200
    with pytest.raises(RuntimeError, match="retained compensation history"):
        await migrate(auth_env.database_url, "downgrade", "0034_finding_review")
    assert await actions(auth_env) == ["agreed"]
