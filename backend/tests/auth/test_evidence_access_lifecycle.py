import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import evidence_access as access
from tests.auth.support import PASSWORD, post
from tests.auth.test_evidence import listing
from tests.auth.test_evidence_access import OPTIONS, issue, prepare, read
from tests.auth.test_property import write
from tests.media_scanner_fixture import synthetic_scanner

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("action", ["document_remove", "photo_remove", "archive", "closure"])
async def test_owner_actions_close_existing_staff_grants_and_preserve_all_files(auth_env, action):
    with synthetic_scanner() as (port, _):
        async with (
            auth_env.client(**OPTIONS, media_clamav_port=port) as owner,
            auth_env.client(**OPTIONS) as admin,
            auth_env.client(**OPTIONS) as verifier,
        ):
            parent, photo = await prepare(auth_env, owner, admin, verifier)
            category = "photo_review" if action == "photo_remove" else "identity"
            grant = (await issue(verifier, parent, category)).json()["id"]
            assert (await read(verifier, grant)).status_code == 200
            if action == "document_remove":
                document = next(
                    item
                    for item in (await listing(owner, parent)).json()["items"]
                    if item["purpose"] == "identity"
                )
                result = await write(
                    owner, f"/{parent}/evidence/{document['id']}/remove", {"expected_version": 1}
                )
            elif action == "photo_remove":
                result = await write(
                    owner, f"/{parent}/photos/{photo['id']}/remove", {"expected_version": 1}
                )
            elif action == "archive":
                result = await write(owner, f"/{parent}/archive", {"expected_version": 1})
            else:
                result = await post(
                    owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            assert result.status_code in {200, 202}
            assert (await read(verifier, grant)).status_code in {404, 409}
            files = [
                path
                for directory in ("photos", "derivatives", "evidence", "evidence-derivatives")
                for path in (auth_env.mailbox / directory).iterdir()
            ]
            assert len(files) == 8
            async with AsyncSession(auth_env.engine) as db:
                assert await access.history_findings(db) == 0
