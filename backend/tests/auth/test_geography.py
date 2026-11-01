import asyncio
import uuid

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.permissions import permissions_for
from app.models.auth import AuthSession, User
from app.models.geography import GeographyNode, PropertyLocation, PropertyLocationEvent
from app.models.property import Property
from tests.auth.support import PASSWORD, csrf, login, migrate, post, register
from tests.auth.test_lifecycle import administrator
from tests.auth.test_property import ROOT, create, landlord, write
from tests.auth.test_review import act, prepare_review, read_review

pytestmark = pytest.mark.integration
CATALOG = "/api/v1/auth/geography"


async def add(client, kind="country", parent=None, label="Synthetic Country", **extra):
    return await post(
        client,
        "geography",
        {
            "request_id": str(uuid.uuid4()),
            "kind": kind,
            "parent_id": parent,
            "label": label,
            **extra,
        },
    )


async def tree(client, unit=True):
    country = (await add(client)).json()["id"]
    region = (await add(client, "region", country, "Synthetic FCT")).json()["id"]
    parent = region
    if unit:
        parent = (
            await add(client, "administrative_unit", region, "Synthetic Area Council")
        ).json()["id"]
    area = (await add(client, "neighborhood", parent, "Synthetic Neighborhood")).json()["id"]
    estate = (await add(client, "locality", area, "Synthetic Estate")).json()["id"]
    return country, region, area, estate


async def read(client, parent):
    response = await client.get(f"{ROOT}/{parent}/location")
    assert response.status_code == 200
    return response.json()


async def choose(client, parent, node, view=None, **extra):
    view = view or await read(client, parent)
    return await write(
        client,
        f"/{parent}/location",
        {
            "node_id": node,
            "expected_version": view["version"],
            "expected_property_version": view["property_version"],
            **extra,
        },
    )


async def test_catalog_hierarchy_paths_pagination_and_private_provisional_selection(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner:
        await administrator(auth_env, admin, role="privileged_administrator")
        country, _, area, estate = await tree(admin)
        await landlord(auth_env, owner)
        parent = (await create(owner, private_address="Hidden exact address")).json()["id"]
        unknown = await read(owner, parent)
        assert unknown["node_id"] is None and unknown["path"] == [] and unknown["version"] == 0
        result = await choose(owner, parent, estate)
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        selected = result.json()
        assert len(selected["path"]) == 5 and selected["path"][0]["id"] == country
        assert not selected["pilot_approved"] and selected["version"] == 1
        for private in ("Hidden exact address", "owner@example.com", "actor_user_id", "label_key"):
            assert private not in result.text
        assert (await choose(owner, parent, area)).status_code == 200
        assert (await choose(owner, parent, None)).json()["path"] == []
        assert (await read(owner, parent))["property_version"] == 4
        page = await owner.get(CATALOG, params={"parent_id": area, "page_size": 1})
        assert page.status_code == 200 and len(page.json()["path"]) == 4
        assert not page.json()["can_manage"] and not page.json()["items"][0]["pilot_approved"]
        assert (await add(admin, "locality", area, "Synthetic Second Estate")).status_code == 200
        assert (await owner.get(CATALOG, params={"parent_id": area, "page_size": 1})).json()[
            "has_more"
        ]
        checks = (await read_review(owner, parent))["publication_checks"]
        assert next(c for c in checks if c["key"] == "coverage")["status"] == "blocked"


async def test_optional_admin_unit_retry_and_casefolded_sibling_uniqueness(auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        _, _, area, _ = await tree(admin, unit=False)
        response = await admin.get(CATALOG, params={"parent_id": area})
        assert len(response.json()["path"]) == 3
        request_id = str(uuid.uuid4())
        first = await add(admin, label="  Synthetic   Second Country ", request_id=request_id)
        assert first.status_code == 200 and first.json()["label"] == "Synthetic Second Country"
        assert (
            await add(admin, label="synthetic second country", request_id=request_id)
        ).json() == first.json()
        assert (await add(admin, label="SYNTHETIC SECOND COUNTRY")).status_code == 409
        assert (
            await add(admin, label="Different Country", request_id=request_id)
        ).status_code == 409
        assert (await admin.get(CATALOG, params={"page_size": 101})).status_code == 422
        assert (await admin.get(CATALOG, params={"page": 0})).status_code == 422


@pytest.mark.parametrize(
    "role",
    ["administrator", "property_verifier", "field_reporter", "research_analyst", "founder_private"],
)
async def test_non_privileged_staff_cannot_read_or_manage_catalog(role, auth_env):
    if role == "research_analyst":
        # M2 research accounts are not provisioned by the guarded M1 helper.
        assert "geography:manage" not in permissions_for([role])
        return
    async with auth_env.client() as client:
        await administrator(auth_env, client, role=role)
        assert (await client.get(CATALOG)).status_code == 403
        assert (await add(client)).status_code == 403


async def test_anonymous_tenant_owner_and_staff_mfa_boundaries(auth_env):
    async with auth_env.client() as owner, auth_env.client() as other, auth_env.client() as admin:
        assert (await owner.get(CATALOG)).status_code == 401
        payload = await register(owner)
        assert (await login(owner, payload)).status_code == 200
        assert (await owner.get(CATALOG)).status_code == 403
        assert (await add(owner)).status_code == 403
        await landlord(auth_env, other, "other@example.com")
        parent = (await create(other)).json()["id"]
        assert (await owner.get(f"{ROOT}/{parent}/location")).status_code == 403
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await admin.get(f"{ROOT}/{parent}/location")).status_code == 403
        async with auth_env.engine.begin() as db:
            await db.execute(
                update(AuthSession)
                .where(
                    AuthSession.user_id
                    == select(User.id).where(User.email == "admin@example.com").scalar_subquery()
                )
                .values(mfa_authenticated_at=None)
            )
        assert (await admin.get(CATALOG)).status_code == 401
        assert (await add(admin)).status_code == 401


@pytest.mark.parametrize(
    "extra",
    [
        {"label": "\u202eHidden"},
        {"label": "<b>Place</b>"},
        {"label": "\nPlace"},
        {"label": " "},
        {"label": "x" * 81},
        {"label": "\ufb03" * 60},
        {"kind": "approved"},
        {"pilot_approved": True},
        {"coordinates": [0, 0]},
        {"parent_id": "invalid"},
    ],
)
async def test_invalid_catalog_inputs_and_coverage_injection(extra, auth_env):
    async with auth_env.client() as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await add(admin, **extra)).status_code == 422
        assert (await admin.get(CATALOG)).json()["items"] == []


async def test_hierarchy_selection_validation_csrf_origin_and_body_limits(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner:
        await administrator(auth_env, admin, role="privileged_administrator")
        country, region, area, _ = await tree(admin)
        for kind, parent in (
            ("region", None),
            ("country", country),
            ("locality", region),
            ("neighborhood", area),
        ):
            assert (await add(admin, kind, parent)).status_code == 422
        assert (await add(admin, "region", str(uuid.uuid4()))).status_code == 404
        assert (
            await admin.get(CATALOG, params={"parent_id": str(uuid.uuid4())})
        ).status_code == 404
        body = {
            "request_id": str(uuid.uuid4()),
            "parent_id": None,
            "kind": "country",
            "label": "Synthetic Other",
        }
        assert (await admin.post(CATALOG, json=body)).status_code == 403
        token = await csrf(admin)
        assert (
            await admin.post(
                CATALOG,
                json=body,
                headers={"Origin": "https://evil.invalid", "X-CSRF-Token": token},
            )
        ).status_code == 403
        assert (
            await admin.post(
                CATALOG,
                content=b"x" * 16385,
                headers={
                    "Origin": "http://testserver",
                    "Content-Type": "application/json",
                    "X-CSRF-Token": token,
                },
            )
        ).status_code == 413
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        assert (await choose(owner, parent, country)).status_code == 422
        assert (await choose(owner, parent, str(uuid.uuid4()))).status_code == 404
        assert (await choose(owner, parent, area, expected_version=True)).status_code == 422
        assert (await choose(owner, parent, area, pilot_approved=True)).status_code == 422
        body = {"node_id": area, "expected_version": 0, "expected_property_version": 1}
        assert (await owner.post(f"{ROOT}/{parent}/location", json=body)).status_code == 403
        assert (await read(owner, parent))["version"] == 0


async def test_selection_cannot_revive_availability_review_or_creation_retry(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner:
        await administrator(auth_env, admin, role="privileged_administrator")
        _, _, area, _ = await tree(admin)
        _, parent = await prepare_review(auth_env, owner)
        original = (await act(owner, parent)).json()
        assert (await choose(owner, parent, area)).status_code == 200
        assert (await read_review(owner, parent))["reason"] == "changed"
        assert (await owner.get(f"{ROOT}/{parent}/availability")).json()["reason"] == "changed"
        assert (await choose(owner, parent, None)).status_code == 200
        final = await read_review(owner, parent)
        assert (
            final["context_digest"] != original["context_digest"]
            and not final["publication_eligible"]
        )
        request_id = str(uuid.uuid4())
        another = (await create(owner, request_id=request_id)).json()["id"]
        assert (await choose(owner, another, area)).status_code == 200
        assert (await create(owner, request_id=request_id)).json()["id"] == another


async def test_concurrent_selection_duplicate_creation_and_lost_ack_retry(auth_env):
    async with (
        auth_env.client() as first,
        auth_env.client() as second,
        auth_env.client() as admin,
        auth_env.client() as other_admin,
    ):
        await administrator(auth_env, admin, role="privileged_administrator")
        # Two independent privileged actors race the same immutable sibling label.
        await administrator(
            auth_env, other_admin, "second-admin@example.com", "privileged_administrator"
        )
        responses = await asyncio.gather(add(admin), add(other_admin))
        assert sorted(r.status_code for r in responses) == [200, 409]
        country = next(r.json()["id"] for r in responses if r.status_code == 200)
        region = (await add(admin, "region", country, "Synthetic Region")).json()["id"]
        area = (await add(admin, "neighborhood", region, "Synthetic Area")).json()["id"]
        payload = await landlord(auth_env, first)
        assert (await login(second, payload)).status_code == 200
        parent = (await create(first)).json()["id"]
        view = await read(first, parent)
        results = await asyncio.gather(
            choose(first, parent, area, view), choose(second, parent, None, view)
        )
        assert sorted(r.status_code for r in results) == [200, 409]
        assert (await choose(first, parent, area, view)).status_code == 409
        assert (await read(first, parent))["version"] == 1


@pytest.mark.parametrize("operation", ["archive", "closure", "suspend", "cross_owner"])
async def test_owner_lifecycle_and_record_scope(operation, auth_env):
    async with auth_env.client() as owner, auth_env.client() as other:
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        view = (await choose(owner, parent, None)).json()
        if operation == "archive":
            assert (
                await write(owner, f"/{parent}/archive", {"expected_version": 2})
            ).status_code == 200
            assert not (await read(owner, parent))["can_update"]
            assert (await choose(owner, parent, None, view)).status_code == 409
        elif operation == "closure":
            assert (
                await post(
                    owner, "closure-request", {"password": PASSWORD, "confirmation": "CLOSE"}
                )
            ).status_code == 202
            assert (await owner.get(f"{ROOT}/{parent}/location")).status_code == 401
        elif operation == "suspend":
            async with auth_env.engine.begin() as db:
                await db.execute(update(User).values(status="suspended"))
            assert (await owner.get(CATALOG)).status_code == 401
            assert (await choose(owner, parent, None, view)).status_code == 401
        else:
            await landlord(auth_env, other, "other@example.com")
            for target in (parent, str(uuid.uuid4())):
                assert (await other.get(f"{ROOT}/{target}/location")).status_code == 404
                assert (await choose(other, target, None, view)).status_code == 404
        async with auth_env.engine.connect() as db:
            assert await db.scalar(select(func.count()).select_from(PropertyLocationEvent)) == 1


async def test_post_flush_failure_rolls_back_selection_and_parent(auth_env, monkeypatch):
    from app.services.geography import record_event

    def fail(*args):
        raise SQLAlchemyError("synthetic location audit failure")

    async with auth_env.client() as owner:
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        monkeypatch.setattr("app.services.geography.record_event", fail)
        assert (await choose(owner, parent, None)).status_code == 503
        assert (await read(owner, parent))["property_version"] == 1
        monkeypatch.setattr("app.services.geography.record_event", record_event)
        view = (await choose(owner, parent, None)).json()
        monkeypatch.setattr("app.services.geography.record_event", fail)
        assert (await choose(owner, parent, None, view)).status_code == 503
        assert (await read(owner, parent))["version"] == 1


async def test_durable_catalog_and_owner_write_quotas(auth_env):
    async with auth_env.client(auth_admin_mutation_limit=1) as admin:
        await administrator(auth_env, admin, role="privileged_administrator")
        assert (await add(admin)).status_code == 200
        cookies = dict(admin.cookies)
    async with auth_env.client(auth_admin_mutation_limit=1) as admin:
        admin.cookies.update(cookies)
        assert (await add(admin, label="Synthetic Other")).status_code == 429
    async with auth_env.client(property_write_limit=2) as owner:
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        view = (await choose(owner, parent, None)).json()
        cookies = dict(owner.cookies)
    async with auth_env.client(property_write_limit=2) as owner:
        owner.cookies.update(cookies)
        assert (await choose(owner, parent, None, view)).status_code == 429


async def test_constraints_and_additive_migration_preserve_existing_property(auth_env):
    async with auth_env.client() as admin, auth_env.client() as owner:
        await administrator(auth_env, admin, role="privileged_administrator")
        country, _, area, _ = await tree(admin)
        await landlord(auth_env, owner)
        parent = (await create(owner)).json()["id"]
        assert (await choose(owner, parent, area)).status_code == 200
        async with auth_env.engine.begin() as db:
            for statement in (
                update(GeographyNode)
                .where(GeographyNode.id == uuid.UUID(area))
                .values(parent_id=uuid.UUID(country)),
                update(PropertyLocation).values(version=0),
                update(PropertyLocation).values(node_id=uuid.UUID(country), node_kind="country"),
            ):
                with pytest.raises(IntegrityError):
                    async with db.begin_nested():
                        await db.execute(statement)
    await migrate(auth_env.database_url, "downgrade", "0014_preliminary_triage")
    await migrate(auth_env.database_url, "upgrade", "head")
    await migrate(auth_env.database_url, "check")
    async with auth_env.engine.connect() as db:
        assert await db.scalar(select(Property.version)) == 2
        assert await db.scalar(select(func.count()).select_from(GeographyNode)) == 0
        assert await db.scalar(select(func.count()).select_from(PropertyLocation)) == 0
