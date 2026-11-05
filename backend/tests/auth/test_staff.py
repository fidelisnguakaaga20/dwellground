import uuid

import pytest
from sqlalchemy import func, select

from app.core.permissions import permissions_for
from app.models.auth import AuthAuditLog, MfaBackupCode, StaffMfa, User
from app.models.staff import StaffEvent
from app.schemas.staff import OpenWork
from app.services import staff as staff_service
from tests.auth.support import PASSWORD, post, register
from tests.auth.test_lifecycle import administrator
from tests.auth.test_mfa import finish, staff_login, start
from tests.auth.test_recovery import latest_token, messages

pytestmark = pytest.mark.integration
ROOT = "/api/v1/auth"
CHOSEN = "Chosen staff passphrase 2026!"


async def privileged(auth_env, client):
    return await administrator(
        auth_env, client, email="root@example.com", role="privileged_administrator"
    )


async def invite(admin, email="new.verifier@example.com", role="property_verifier", **extra):
    payload = {
        "email": email,
        "full_name": "Synthetic New Staff",
        "role": role,
        "request_id": str(uuid.uuid4()),
        **extra,
    }
    return await post(admin, "staff", payload)


async def act(admin, account, action, reason="security_review", **extra):
    payload = {
        "action": action,
        "reason": reason,
        "expected_version": account["version"],
        "request_id": str(uuid.uuid4()),
        **extra,
    }
    return await post(admin, f"staff/{account['id']}/change", payload)


async def accept(client, email, token, password=CHOSEN):
    """Chooses the password (first time) and confirms the authenticator."""
    started = await start(client, {"email": email, "password": password, "bootstrap_token": token})
    assert started.status_code == 200, started.text
    confirmed = await finish(client, started.json())
    assert confirmed.status_code == 200
    return confirmed.json()["backup_codes"]


async def test_invitation_lets_the_new_person_choose_a_password(auth_env):
    async with (
        auth_env.client() as root,
        auth_env.client() as invitee,
        auth_env.client() as stranger,
    ):
        await privileged(auth_env, root)
        created = await invite(root)
        assert created.status_code == 201
        account = created.json()
        assert account["setup"] == "invited" and account["role"] == "property_verifier"
        assert account["version"] == 1 and account["invite_expires_at"]
        # The token travels only by (local) email; it is never in an API response.
        assert "token" not in created.text
        [mail] = messages(auth_env, "staff_invite")
        assert mail["recipient"] == "new.verifier@example.com"
        assert "/staff-setup#token=" in mail["link"]
        token = latest_token(auth_env, "staff_invite")
        # Wrong token: the generic setup error, whether or not the account exists.
        wrong = await start(
            stranger,
            {"email": "new.verifier@example.com", "password": CHOSEN, "bootstrap_token": "A" * 43},
        )
        assert wrong.status_code == 401
        # A weak password is reported only once the token proves the invitation.
        weak = await start(
            invitee,
            {"email": "new.verifier@example.com", "password": "short", "bootstrap_token": token},
        )
        assert weak.status_code == 422
        codes = await accept(invitee, "new.verifier@example.com", token)
        security = (await invitee.get(f"{ROOT}/security")).json()
        assert "verification:respond" in security["permissions"]
        # The chosen password now works with MFA; the email counts as confirmed.
        async with auth_env.client() as later:
            login = await staff_login(
                later, {"email": "new.verifier@example.com", "password": CHOSEN}, codes[0]
            )
            assert login.status_code == 200
        async with auth_env.engine.connect() as db:
            confirmed = await db.scalar(
                select(User.email_verified_at).where(User.email == "new.verifier@example.com")
            )
            assert confirmed is not None
        [listed] = (await root.get(f"{ROOT}/staff")).json()["items"]
        assert listed["setup"] == "complete" and listed["last_sign_in_at"]
        # The invitation token is single use.
        async with auth_env.client() as again:
            reuse = await start(
                again,
                {"email": "new.verifier@example.com", "password": CHOSEN, "bootstrap_token": token},
            )
            assert reuse.status_code == 401


async def test_retries_duplicates_and_local_only_addresses(auth_env):
    async with auth_env.client() as root:
        await privileged(auth_env, root)
        request_id = str(uuid.uuid4())
        first = await invite(root, request_id=request_id)
        repeat = await invite(root, request_id=request_id)
        assert first.status_code == 201 and repeat.status_code == 201
        assert first.json()["id"] == repeat.json()["id"]
        assert len(messages(auth_env, "staff_invite")) == 1
        assert (await invite(root)).status_code == 409  # same email, new request
        real = await invite(root, email="someone@gmail.com")
        assert real.status_code == 422
        bad_role = await invite(root, email="x@example.com", role="privileged_administrator")
        assert bad_role.status_code == 422
        founder = await invite(root, email="y@example.com", role="founder_private")
        assert founder.status_code == 422


async def test_only_sole_privileged_administrators_manage_operational_staff(auth_env):
    async with (
        auth_env.client() as root,
        auth_env.client() as admin,
        auth_env.client() as renter,
        auth_env.client() as guest,
    ):
        await privileged(auth_env, root)
        await administrator(auth_env, admin)
        await register(renter, "renter@example.com")
        assert (await guest.get(f"{ROOT}/staff")).status_code == 401
        for client in (admin, renter):
            assert (await client.get(f"{ROOT}/staff")).status_code in (401, 403)
            assert (await invite(client, email="z@example.com")).status_code in (401, 403)
        listed = (await root.get(f"{ROOT}/staff")).json()["items"]
        # The administrator is listed; the privileged administrator (self) is not.
        assert [item["email"] for item in listed] == ["admin@example.com"]
        async with auth_env.engine.connect() as db:
            root_id = await db.scalar(select(User.id).where(User.email == "root@example.com"))
        self_change = await act(root, {"id": str(root_id), "version": 0}, "suspend")
        assert self_change.status_code == 404
    assert "staff:manage" in permissions_for(["privileged_administrator"])
    for roles in (
        ["administrator"],
        ["privileged_administrator", "administrator"],
        ["founder_private"],
        ["tenant"],
    ):
        assert "staff:manage" not in permissions_for(roles)


async def test_suspension_role_change_and_authenticator_reset(auth_env, monkeypatch):
    async with auth_env.client() as root, auth_env.client() as admin:
        await privileged(auth_env, root)
        await administrator(auth_env, admin)
        [account] = (await root.get(f"{ROOT}/staff")).json()["items"]
        assert account["open_work"] == {"verification": 0, "area": 0, "reports": 0}
        # Suspension ends every session at once.
        suspended = await act(root, account, "suspend")
        assert suspended.status_code == 200 and suspended.json()["status"] == "suspended"
        assert (await admin.get(f"{ROOT}/security")).status_code == 401
        stale = await act(root, account, "reactivate")
        assert stale.status_code == 409
        account = suspended.json()
        assert (await act(root, account, "suspend")).status_code == 409
        account = (await act(root, account, "reactivate")).json()
        assert account["status"] == "active"
        # A role change is refused while the person holds open work.
        busy = OpenWork(verification=1, area=0, reports=0)

        async def holding(database, user_id):
            return busy

        monkeypatch.setattr(staff_service, "open_work", holding)
        refused = await act(root, account, "change_role", "role_change", role="property_verifier")
        assert refused.status_code == 409
        monkeypatch.undo()
        same = await act(root, account, "change_role", "role_change", role="administrator")
        assert same.status_code == 422
        moved = await act(root, account, "change_role", "role_change", role="field_reporter")
        assert moved.status_code == 200 and moved.json()["role"] == "field_reporter"
        account = moved.json()
        # Lost phone: the authenticator and backup codes go, the password stays.
        reset = await act(root, account, "reset_mfa", "lost_device")
        assert reset.status_code == 200 and reset.json()["setup"] == "invited"
        async with auth_env.engine.connect() as db:
            user_id = uuid.UUID(account["id"])
            factors = await db.scalar(
                select(func.count()).select_from(StaffMfa).where(StaffMfa.user_id == user_id)
            )
            assert factors == 0
            codes = await db.scalar(
                select(func.count())
                .select_from(MfaBackupCode)
                .where(MfaBackupCode.user_id == user_id)
            )
            assert codes == 0
        account = reset.json()
        # A resent token replaces the first one.
        first = latest_token(auth_env, "staff_mfa_reset")
        resent = await act(root, account, "resend_invite", "lost_device")
        assert resent.status_code == 200
        second = latest_token(auth_env, "staff_mfa_reset")
        assert first != second
        async with auth_env.client() as old_token:
            reused = await start(
                old_token,
                {"email": "admin@example.com", "password": PASSWORD, "bootstrap_token": first},
            )
            assert reused.status_code == 401
        async with auth_env.client() as again:
            await accept(again, "admin@example.com", second, password=PASSWORD)
            security = (await again.get(f"{ROOT}/security")).json()
            assert "area_observations:submit" in security["permissions"]
        history = (await root.get(f"{ROOT}/staff/{account['id']}/events")).json()["items"]
        assert [item["action"] for item in history] == [
            "invite_resent",
            "mfa_reset",
            "role_changed",
            "reactivated",
            "suspended",
        ]
        assert history[2]["previous_role"] == "administrator"
        assert history[2]["role"] == "field_reporter"
        assert "token" not in str(history)
        async with auth_env.engine.connect() as db:
            actions = set(
                (
                    await db.scalars(
                        select(AuthAuditLog.action).where(AuthAuditLog.user_id == user_id)
                    )
                ).all()
            )
            assert {"staff_role_changed", "mfa_reset"} <= actions
            assert await db.scalar(select(func.count()).select_from(StaffEvent)) == 5
