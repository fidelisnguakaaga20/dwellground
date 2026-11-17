"""Laptop load test for F31 (D5, decision 176). Synthetic data only.

    load_test.py seed [--listings 600] [--tenants 650] [--workers 4]
    load_test.py serve                  the API on 127.0.0.1:8200 for the test only
    load_test.py run [--minutes 15]     drive traffic and write a report

Everything happens in the guarded ``dwellground_auth_test`` database on this project's
cluster: the sandbox the backend and browser tests use and reset. Nothing reaches the
development, live-test or any other database, and the preview (3000/8100) and other
projects' ports are left alone.

Listings are created through the application's own API and approval chain (owner,
verifier, administrator), as the backend positive-path tests do, including their one
stand-in: an accepted finding counts without the "supports further review" outcome, whose
real evidence chain the F21 tests cover. ``serve`` applies the same stand-in in its own
process only. Real positive findings would add a few grant lookups per listing, so these
numbers slightly understate the work per listing.

The traffic generator is open-loop: requests start on a fixed schedule whether or not
earlier ones have finished, and latency is measured from the scheduled start, so a slow
server cannot hide its queueing. Each simulated visitor has its own made-up address from
the 198.18.0.0/15 benchmarking range, passed the way the free Cloudflare tunnel passes real
visitors' addresses, so the application's normal rate limits stay on. Laptop numbers are
labelled as such and are not the SRS 40 measurement, which needs a server of the pilot's
size (docs/LOAD_TEST_PLAN.md).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import os
import random
import secrets
import shutil
import socket
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from keep_awake import keep_awake

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
STATE = ROOT / ".cache" / "load-test"
MEDIA = STATE / "media"
REPORTS = ROOT / ".cache" / "load-test-reports"
HOST, PORT = "127.0.0.1", 8200
ORIGIN = "http://127.0.0.1:3000"
LISTINGS_PER_OWNER = 4
# The application's own business rules (app/services/enquiry.py and viewing.py).
DAILY_ENQUIRIES, ACTIVE_VIEWINGS = 5, 3
READ_MIX = (("search", 45), ("listing", 30), ("photo", 15), ("areas", 10))
WRITE_MIX = (("save", 50), ("enquiry", 30), ("viewing", 20))
# At most this many requests open at once. Beyond it the server is already far behind
# its targets; further requests are recorded as failed ("not sent"), so an overloaded
# server shows in the report instead of jamming the generator (12 November 2026 run).
MAX_OPEN = 200
# SRS 40 assumes a 2 vCPU server, which runs one API process per processor.
API_PROCESSES = 2
SERVE = STATE / "serve.json"


def load_backend():
    sys.path.insert(0, str(BACKEND))
    os.chdir(BACKEND)


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def read_state() -> dict:
    path = STATE / "state.json"
    if not path.exists():
        raise SystemExit("Run load_test.py seed first.")
    return json.loads(path.read_text(encoding="utf-8"))


def stand_in():
    """The backend tests' stand-in for positive findings (tests/auth/test_publication.py)."""
    from app.services import publication

    def passed_without_outcome(event, timestamp):
        return event.action == "accepted" and timestamp < event.expires_at

    publication.supports = passed_without_outcome


def environment(state):
    from app.core.config import Settings
    from pydantic import SecretStr
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool
    from tests.auth.support import AuthEnvironment

    url = Settings().auth_test_database_url
    if url is None:
        raise SystemExit("Start scripts/dev_database.py first (no auth test database).")
    engine = create_async_engine(url.get_secret_value(), poolclass=NullPool)
    return AuthEnvironment(
        url,
        engine,
        MEDIA,
        phone_otp_key=SecretStr(state["phone_otp_key"]),
        mfa_encryption_key=SecretStr(state["mfa_encryption_key"]),
    )


def client_options(port=None):
    from tests.auth.test_verification_finding import OPTIONS

    return {**OPTIONS, **({"media_clamav_port": port} if port else {})}


@contextlib.asynccontextmanager
async def application(env, settings):
    """One in-process app shared by many clients, each with its own peer address."""
    from app.main import create_app
    from asgi_lifespan import LifespanManager

    app = create_app(env.settings(**settings))
    async with LifespanManager(app, startup_timeout=30):
        yield app


def visitor(app, peer):
    from httpx import ASGITransport, AsyncClient

    origin = "http://testserver"
    return AsyncClient(
        transport=ASGITransport(app=app, client=(peer, 43210)),
        base_url=origin,
        headers={"Origin": origin},
    )


async def register_tenants(env, settings, numbers) -> list[str]:
    """Verified synthetic tenants. Each signs up from its own made-up address, because
    the application allows at most 100 sign-ups per address (as it should)."""
    from app.models.auth import User
    from sqlalchemy import update
    from tests.auth.support import post
    from tests.auth.test_property import verified_account

    emails = []
    async with application(env, settings) as app:
        for number in numbers:
            email = f"load-tenant-{number}@example.com"
            async with visitor(app, address(20_000 + number)) as tenant:
                await verified_account(env, tenant, email)
                await post(tenant, "logout", {})
            # Enquiries and viewing requests need a verified phone, as in the tests.
            async with env.engine.begin() as connection:
                await connection.execute(
                    update(User)
                    .where(User.email == email)
                    .values(
                        phone_verified_at=datetime.now(UTC),
                        verified_phone=f"+2347{number:09d}",
                    )
                )
            emails.append(email)
    return emails


async def add_tenants(count: int) -> None:
    """Add tenants to an existing seed; rebuild its listing list from the database if a
    worker stopped before writing it."""
    from app.models.property import Property
    from app.models.publication import ListingPublication
    from sqlalchemy import select
    from tests.auth.support import assert_owned_auth_database

    stand_in()
    state = read_state()
    env = environment(state)
    try:
        await assert_owned_auth_database(env.engine, env.database_url)
        if not state.get("listings"):
            async with env.engine.connect() as connection:
                ids = (
                    await connection.scalars(
                        select(Property.id).join(
                            ListingPublication,
                            ListingPublication.property_id == Property.id,
                        )
                    )
                ).all()
            state["listings"], state["photos"] = [], {}
            async with (
                application(env, client_options()) as app,
                visitor(app, "198.18.99.1") as reader,
            ):
                for parent in map(str, ids):
                    response = await reader.get(f"/api/v1/listings/{parent}")
                    if response.status_code == 200:
                        state["listings"].append(parent)
                        state["photos"][parent] = response.json()["photo_ids"]
            print(f"Recovered {len(state['listings'])} published listings.", flush=True)
        state.setdefault("tenants", [])
        first = len(state["tenants"])
        state["tenants"] += await register_tenants(
            env, client_options(), range(first, first + count)
        )
        write_json(STATE / "state.json", state)
        print(f"{len(state['tenants'])} tenants now.", flush=True)
    finally:
        await env.engine.dispose()


async def seed_registry(state) -> None:
    from tests.auth.support import (
        assert_owned_auth_database,
        clear_auth_records,
        migrate,
    )
    from tests.auth.test_evidence_policy import record as record_policy
    from tests.auth.test_evidence_policy import recorded_payload
    from tests.auth.test_pilot import approved_payload, setup_registry
    from tests.auth.test_pilot import record as record_pilot

    env = environment(state)
    try:
        await assert_owned_auth_database(env.engine, env.database_url)
        await migrate(env.database_url, "upgrade", "head")
        await clear_auth_records(env.engine)
        async with env.client(**client_options()) as policy:
            _, region, area, second, _ = await setup_registry(env, policy)
            assert (await record_policy(policy, recorded_payload())).status_code == 200
            result = await record_pilot(
                policy, approved_payload(region, [area, second])
            )
            assert result.status_code == 200, result.status_code
        state["areas"] = [area, second]
    finally:
        await env.engine.dispose()


async def seed_part(part: int, first: int, count: int, tenants: range) -> None:
    """One worker: its own administrator, verifier, owners and tenants."""
    from app.models.auth import User
    from app.services import media
    from app.services import verification_finding as findings
    from sqlalchemy import update
    from tests.auth.support import assert_owned_auth_database
    from tests.auth.test_assignment import assign, respond
    from tests.auth.test_availability import declare
    from tests.auth.test_finding_review import decide as decide_finding
    from tests.auth.test_geography import choose
    from tests.auth.test_lifecycle import administrator
    from tests.auth.test_listing_details import save_details
    from tests.auth.test_media import runtime
    from tests.auth.test_photo import upload as upload_photo
    from tests.auth.test_property import create, landlord
    from tests.auth.test_publication import availability, decide
    from tests.auth.test_rental import save as save_offer
    from tests.auth.test_review import act
    from tests.auth.test_verification_finding import action as finding_action
    from tests.auth.test_verification_finding import save as save_finding
    from tests.media_scanner_fixture import synthetic_scanner

    stand_in()
    state = read_state()
    area, second = state["areas"]
    env = environment(state)
    result = {"listings": [], "photos": {}, "tenants": []}
    started = time.monotonic()
    try:
        await assert_owned_auth_database(env.engine, env.database_url)
        with synthetic_scanner() as (port, _):
            # Seeding only: one synthetic verifier checks many listings, beyond the
            # normal 60 staff actions per 15 minutes. The load-test server keeps 60.
            settings = {**client_options(port), "auth_admin_mutation_limit": 1000}
            async with (
                env.client(**settings) as admin,
                env.client(**settings) as verifier,
            ):
                await administrator(env, admin, f"load-admin-{part}@example.com")
                await administrator(
                    env,
                    verifier,
                    f"load-verifier-{part}@example.com",
                    "property_verifier",
                )
                verifier_id = (await verifier.get("/api/v1/auth/me")).json()["id"]
                for number in range(first, first + count):
                    if (number - first) % LISTINGS_PER_OWNER == 0:
                        email = f"load-owner-{number}@example.com"
                        async with env.client(**settings) as owner_login:
                            await landlord(env, owner_login, email)
                            cookies = dict(owner_login.cookies)
                        async with env.engine.begin() as connection:
                            await connection.execute(
                                update(User)
                                .where(User.email == email)
                                .values(
                                    phone_verified_at=datetime.now(UTC),
                                    verified_phone=f"+2348{number:09d}",
                                )
                            )
                    async with env.client(**settings) as owner:
                        owner.cookies.update(cookies)
                        parent = (
                            await create(
                                owner,
                                label=f"Synthetic Load Unit {number}",
                                property_type="flat",
                                bedrooms=number % 5,
                                bathrooms=1 + number % 3,
                                furnishing=(
                                    "unfurnished",
                                    "semi_furnished",
                                    "furnished",
                                )[number % 3],
                                area_description="Fictional load-test locality",
                                description="Synthetic accommodation for the laptop load test",
                                private_address=f"Fictional load-test address {number}",
                            )
                        ).json()["id"]
                        rent = 50_000_000 + (number % 40) * 5_000_000
                        offer = await save_offer(
                            owner,
                            parent,
                            available_from="2026-10-01",
                            rent_amount_kobo=rent,
                        )
                        assert offer.status_code == 200, offer.status_code
                        assert (await declare(owner, parent)).status_code == 200
                        node = (area, second)[number % 2]
                        assert (await choose(owner, parent, node)).status_code == 200
                        assert (await upload_photo(owner, parent)).status_code == 200
                        assert await media.run_one(*runtime(owner))
                        assert (await save_details(owner, parent)).status_code == 200
                        assert (await availability(owner, parent)).status_code == 200
                        review = await act(owner, parent)
                        assert review.status_code == 200, review.status_code
                    assigned = await assign(admin, parent, verifier_id)
                    assert assigned.status_code == 200, assigned.status_code
                    assert (await respond(verifier, parent)).status_code == 200
                    for category in findings.CATEGORIES:
                        saved = await save_finding(verifier, parent, category)
                        assert saved.status_code == 200, (
                            saved.status_code,
                            saved.text[:200],
                        )
                        sent = await finding_action(
                            verifier, parent, "submit", category
                        )
                        assert sent.status_code == 200, (
                            sent.status_code,
                            sent.text[:200],
                        )
                        accepted = await decide_finding(admin, parent, category)
                        assert accepted.status_code == 200, accepted.status_code
                    approved = await decide(admin, parent)
                    assert approved.status_code == 200, approved.status_code
                    listing = await admin.get(f"/api/v1/listings/{parent}")
                    assert listing.status_code == 200, listing.status_code
                    result["listings"].append(parent)
                    result["photos"][parent] = listing.json()["photo_ids"]
                    done = number - first + 1
                    if done % 10 == 0 or done == count:
                        elapsed = time.monotonic() - started
                        print(
                            f"worker {part}: {done}/{count} listings ({elapsed:.0f} s)",
                            flush=True,
                        )
            write_json(STATE / f"part-{part}.json", result)
            result["tenants"] = await register_tenants(env, settings, tenants)
        write_json(STATE / f"part-{part}.json", result)
    finally:
        await env.engine.dispose()


def seed(listings: int, tenants: int, workers: int) -> None:
    from cryptography.fernet import Fernet
    from tests.auth.support import PASSWORD

    if STATE.exists():
        shutil.rmtree(STATE)
    MEDIA.mkdir(parents=True)
    started = time.monotonic()
    state = {
        "created_at": datetime.now(UTC).isoformat(),
        "phone_otp_key": secrets.token_urlsafe(32),
        "mfa_encryption_key": Fernet.generate_key().decode("ascii"),
        "tenant_password": PASSWORD,
    }
    asyncio.run(seed_registry(state))
    write_json(STATE / "state.json", state)
    print(
        "Registry, evidence policy and pilot decision ready; starting workers.",
        flush=True,
    )
    processes = []
    for part in range(workers):
        first = part * listings // workers
        last = (part + 1) * listings // workers
        tenant_first = part * tenants // workers
        tenant_last = (part + 1) * tenants // workers
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "seed-part",
            str(part),
            str(first),
            str(last - first),
            str(tenant_first),
            str(tenant_last),
        ]
        processes.append(subprocess.Popen(command, cwd=ROOT))
    codes = [process.wait() for process in processes]
    if any(codes):
        raise SystemExit(f"A seeding worker failed (exit codes {codes}).")
    state |= {"listings": [], "photos": {}, "tenants": []}
    for part in range(workers):
        result = json.loads((STATE / f"part-{part}.json").read_text(encoding="utf-8"))
        state["listings"] += result["listings"]
        state["photos"] |= result["photos"]
        state["tenants"] += result["tenants"]
    state["seconds"] = round(time.monotonic() - started)
    write_json(STATE / "state.json", state)
    print(
        f"Seeded {len(state['listings'])} published listings and {len(state['tenants'])} "
        f"tenants in {state['seconds']} s.",
        flush=True,
    )


def port_free(port: int) -> bool:
    with socket.socket() as probe:
        return probe.connect_ex((HOST, port)) != 0


def serve(processes: int = API_PROCESSES) -> None:
    import uvicorn
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool
    from tests.auth.support import assert_owned_auth_database

    state = read_state()
    if not port_free(PORT):
        raise SystemExit(f"Port {PORT} is in use; nothing was started.")
    env = environment(state)

    async def guard():
        engine = create_async_engine(
            env.database_url.get_secret_value(), poolclass=NullPool
        )
        try:
            await assert_owned_auth_database(engine, env.database_url)
        finally:
            await engine.dispose()

    asyncio.run(guard())
    write_json(SERVE, {"processes": processes})
    print(
        f"Load-test API on http://{HOST}:{PORT} (auth test database, "
        f"{processes} processes).",
        flush=True,
    )
    uvicorn.run(
        "load_test:api",
        factory=True,
        app_dir=str(ROOT / "scripts"),
        workers=processes,
        host=HOST,
        port=PORT,
        log_level="warning",
        timeout_keep_alive=75,
    )


def api():
    """The load-test application, built in each server process."""
    from app.main import create_app

    load_backend()
    stand_in()
    settings = environment(read_state()).settings(
        **client_options(),
        auth_allowed_origins=[ORIGIN],
        client_address_header="cf-connecting-ip",
        database_timeout_seconds=3,
        # The application's default; the test profile turns background re-checks off.
        public_index_refresh_seconds=2,
    )
    return create_app(settings)


def power_state() -> str:
    """Battery charge and whether mains power is connected; laptops throttle on battery."""
    command = (
        "$b = Get-CimInstance Win32_Battery; "
        'if ($b) { "$($b.EstimatedChargeRemaining)% $($b.BatteryStatus)" }'
    )
    try:
        output = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    if len(output) != 2:
        return "unknown"
    return f"{'on battery' if output[1] == '1' else 'plugged in'}, {output[0]} charge"


def address(number: int) -> str:
    return f"198.18.{number // 250}.{number % 250 + 1}"


def percentile(values, share):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(share * len(ordered)) - 1)]


async def run(minutes: float, ramp: float, read_rate: float, write_rate: float) -> int:
    import httpx

    state = read_state()
    total = (ramp + minutes) * 60
    enquiries = math.ceil(total * write_rate * 0.3)
    viewings = math.ceil(total * write_rate * 0.2)
    needed = math.ceil(enquiries / DAILY_ENQUIRIES) + math.ceil(
        viewings / ACTIVE_VIEWINGS
    )
    # Each run uses tenants no earlier run has used: the daily enquiry and viewing
    # allowances are business rules, and a reused tenant would be refused.
    offset = state.get("next_tenant", 0)
    if len(state["tenants"]) - offset < needed:
        raise SystemExit(
            f"{needed} unused tenants are needed for {minutes:g} minutes; "
            f"{len(state['tenants']) - offset} are left. "
            f"Run: load_test.py add-tenants --count {needed - len(state['tenants']) + offset + 20}"
        )
    state["next_tenant"] = offset + needed
    write_json(STATE / "state.json", state)
    if port_free(PORT):
        raise SystemExit("Start load_test.py serve in another window first.")
    listings = state["listings"]
    areas = state["areas"]
    base = f"http://{HOST}:{PORT}/api/v1"
    timeout = httpx.Timeout(30.0)
    random.seed(2026)

    print(f"Signing in {needed} synthetic tenants...", flush=True)
    tenants = []
    for number, email in enumerate(state["tenants"][offset : offset + needed]):
        client = httpx.AsyncClient(
            base_url=base,
            timeout=timeout,
            limits=httpx.Limits(max_connections=8),
            headers={
                "Origin": ORIGIN,
                "cf-connecting-ip": address(10_000 + offset + number),
            },
        )
        token = (await client.get("/auth/csrf")).json()["csrf_token"]
        response = await client.post(
            "/auth/login",
            json={
                "email": email,
                "password": state["tenant_password"],
                "remember_me": False,
            },
            headers={"X-CSRF-Token": token},
        )
        if response.status_code != 200:
            raise SystemExit(f"Tenant sign-in failed with {response.status_code}.")
        token = (await client.get("/auth/csrf")).json()["csrf_token"]
        tenants.append({"client": client, "token": token, "saved": set()})
    enquiry_slots = [t for t in tenants for _ in range(DAILY_ENQUIRIES)]
    viewing_slots = [t for t in tenants for _ in range(ACTIVE_VIEWINGS)]
    random.shuffle(enquiry_slots)
    random.shuffle(viewing_slots)

    results = []  # (kind, measured, latency seconds, status)
    visitors = httpx.AsyncClient(
        base_url=base,
        timeout=timeout,
        limits=httpx.Limits(
            max_connections=MAX_OPEN, max_keepalive_connections=MAX_OPEN
        ),
    )
    open_requests = {"count": 0}
    every_task = []

    def pick(mix):
        roll = random.uniform(0, 100)
        for kind, share in mix:
            roll -= share
            if roll <= 0:
                return kind
        return mix[-1][0]

    def viewing_time():
        day = datetime.now(UTC).date() + timedelta(days=random.randint(2, 25))
        local = datetime(day.year, day.month, day.day, 9 + random.randint(0, 7), 0)
        return (local - timedelta(hours=1)).replace(tzinfo=UTC).isoformat()

    async def read(kind):
        headers = {"cf-connecting-ip": address(random.randrange(2000))}
        if kind == "search":
            params = {}
            if random.random() < 0.6:
                params["area"] = random.choice(areas)
            if random.random() < 0.4:
                params["max_annual_rent"] = random.choice(
                    [800_000, 1_200_000, 2_000_000]
                )
            if random.random() < 0.3:
                params["min_bedrooms"] = random.randint(1, 3)
            if random.random() < 0.2:
                params["furnishing"] = random.choice(["unfurnished", "furnished"])
            if random.random() < 0.3:
                params["page"] = random.randint(2, 3)
            return await visitors.get("/listings", params=params, headers=headers)
        listing = random.choice(listings)
        if kind == "listing":
            return await visitors.get(f"/listings/{listing}", headers=headers)
        if kind == "photo":
            photo = random.choice(state["photos"][listing])
            return await visitors.get(
                f"/listings/{listing}/photos/{photo}", headers=headers
            )
        if random.random() < 0.5:
            return await visitors.get("/areas", headers=headers)
        return await visitors.get(f"/areas/{random.choice(areas)}", headers=headers)

    async def write(kind):
        if kind == "enquiry" and enquiry_slots:
            tenant = enquiry_slots.pop()
            body = {
                "request_id": str(uuid.uuid4()),
                "property_id": random.choice(listings),
                "body": "Is this flat still available? Synthetic load-test enquiry.",
            }
            return await tenant["client"].post(
                "/auth/enquiries", json=body, headers={"X-CSRF-Token": tenant["token"]}
            )
        if kind == "viewing" and viewing_slots:
            tenant = viewing_slots.pop()
            body = {
                "request_id": str(uuid.uuid4()),
                "property_id": random.choice(listings),
                "starts_at": viewing_time(),
            }
            return await tenant["client"].post(
                "/auth/viewings", json=body, headers={"X-CSRF-Token": tenant["token"]}
            )
        tenant = random.choice(tenants)
        listing = random.choice(listings)
        headers = {"X-CSRF-Token": tenant["token"]}
        if listing in tenant["saved"] and random.random() < 0.5:
            tenant["saved"].discard(listing)
            return await tenant["client"].delete(
                f"/listings/{listing}/saved", headers=headers
            )
        tenant["saved"].add(listing)
        return await tenant["client"].put(f"/listings/{listing}/saved", headers=headers)

    async def one(kind, action, scheduled, measured_flag):
        open_requests["count"] += 1
        try:
            response = await action(kind)
            status = response.status_code
        except httpx.HTTPError as error:
            status = type(error).__name__
        except asyncio.CancelledError:
            results.append(
                (kind, measured_flag, time.monotonic() - scheduled, "unfinished")
            )
            raise
        finally:
            open_requests["count"] -= 1
        results.append((kind, measured_flag, time.monotonic() - scheduled, status))

    async def stream(rate, mix, action, label):
        tasks = []
        start = time.monotonic()
        number = 0
        while True:
            scheduled = start + number / rate
            if scheduled - start >= total:
                break
            delay = scheduled - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            kind = pick(mix)
            measured_flag = scheduled - start >= ramp * 60
            # Ramp-up: start at a tenth of the rate and reach it after the ramp.
            if not measured_flag and random.random() > 0.1 + 0.9 * (
                scheduled - start
            ) / (ramp * 60):
                number += 1
                continue
            if open_requests["count"] >= MAX_OPEN:
                results.append((kind, measured_flag, 0.0, "not sent: too many open"))
            else:
                task = asyncio.create_task(one(kind, action, scheduled, measured_flag))
                tasks.append(task)
                every_task.append(task)
            number += 1
            if number % max(1, int(rate * 60)) == 0:
                done = sum(1 for item in results if item[1])
                print(
                    f"{label}: minute {number // int(rate * 60)}, {done} measured",
                    flush=True,
                )
        # Wait at most a minute for requests still in flight; count the rest as failed.
        _, pending = await asyncio.wait(tasks, timeout=60) if tasks else (set(), set())
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.wait(pending)

    # A paused laptop (standby) or a stalled generator makes every latency wrong;
    # record any pause and mark the report invalid instead of reporting it.
    pauses = []

    async def heartbeat():
        last = time.monotonic()
        while True:
            await asyncio.sleep(1)
            current = time.monotonic()
            if current - last > 15:
                pauses.append(round(current - last))
            last = current

    started_at = datetime.now(UTC)
    power = power_state()
    watcher = asyncio.create_task(heartbeat())
    print(
        f"Running a {ramp:g} minute ramp-up then {minutes:g} measured minutes: "
        f"{read_rate:g} reads/s and {write_rate:g} writes/s.",
        flush=True,
    )
    finished = True
    try:
        # Traffic, then at most a minute for open requests; never wait for ever.
        await asyncio.wait_for(
            asyncio.gather(
                stream(read_rate, READ_MIX, read, "reads"),
                stream(write_rate, WRITE_MIX, write, "writes"),
            ),
            timeout=total + 180,
        )
    except TimeoutError:
        finished = False
        for task in every_task:
            task.cancel()
        await asyncio.wait(every_task, timeout=30)
    watcher.cancel()
    await visitors.aclose()
    for tenant in tenants:
        await tenant["client"].aclose()
    return report(
        state,
        results,
        started_at,
        minutes,
        ramp,
        read_rate,
        write_rate,
        f"{power} at start, {power_state()} at end",
        pauses,
        finished,
    )


def report(
    state,
    results,
    started_at,
    minutes,
    ramp,
    read_rate,
    write_rate,
    power,
    pauses,
    finished=True,
) -> int:
    measured = [item for item in results if item[1]]
    expected = {"areas": {"200", "404"}}
    rows = []
    errors = 0
    for kind, _ in READ_MIX + WRITE_MIX:
        items = [item for item in measured if item[0] == kind]
        # Requests never sent count as errors but have no latency to report.
        latencies = [
            item[2] for item in items if not str(item[3]).startswith("not sent")
        ]
        statuses = {}
        for item in items:
            statuses[str(item[3])] = statuses.get(str(item[3]), 0) + 1
        ok = expected.get(kind, {"200", "204"})
        failed = sum(count for status, count in statuses.items() if status not in ok)
        errors += failed

        def ms(share, latencies=latencies):
            return round(1000 * percentile(latencies, share)) if latencies else None

        rows.append(
            {
                "kind": kind,
                "count": len(items),
                "p50_ms": ms(0.5),
                "p95_ms": ms(0.95),
                "p99_ms": ms(0.99),
                "errors": failed,
                "statuses": statuses,
            }
        )
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
    ).stdout.strip()
    processes = (
        json.loads(SERVE.read_text(encoding="utf-8"))["processes"]
        if SERVE.exists()
        else 1
    )
    summary = {
        "label": "LAPTOP RUN - not the SRS 40 measurement (needs a 2 vCPU / 4 GB server)",
        "started_at": started_at.isoformat(),
        "commit": commit,
        "machine": f"this laptop, {os.cpu_count()} logical CPUs, server and generator together",
        "power": power,
        "dataset": {
            "published_listings": len(state["listings"]),
            "tenants": len(state["tenants"]),
            "photos_per_listing": 1,
        },
        "settings": f"test profile, {processes} API process(es), normal rate limits, "
        f"visitor address via cf-connecting-ip, positive-finding stand-in, at most "
        f"{MAX_OPEN} requests open",
        "ramp_minutes": ramp,
        "measured_minutes": minutes,
        "target_reads_per_second": read_rate,
        "target_writes_per_second": write_rate,
        "achieved_per_second": round(len(measured) / (minutes * 60), 1),
        "error_rate_percent": round(100 * errors / max(1, len(measured)), 2),
        "rows": rows,
        "paused_seconds": pauses,
        "finished": finished,
        "valid": not pauses and finished,
    }
    stamp = started_at.strftime("%Y%m%dT%H%M%SZ")
    write_json(REPORTS / f"{stamp}.json", summary)
    lines = [
        f"Load test {stamp} on commit {commit} - {summary['label']}",
        f"Power: {summary['power']}.",
        (
            f"{len(state['listings'])} published listings, {len(state['tenants'])} tenants; "
            f"{ramp:g} min ramp, {minutes:g} min measured at {read_rate:g} reads/s and "
            f"{write_rate:g} writes/s; achieved {summary['achieved_per_second']} requests/s."
        ),
        f"{'request':<10}{'count':>7}{'p50 ms':>9}{'p95 ms':>9}{'p99 ms':>9}{'errors':>8}",
    ]
    for row in rows:
        lines.append(
            f"{row['kind']:<10}{row['count']:>7}{row['p50_ms'] or '-':>9}"
            f"{row['p95_ms'] or '-':>9}{row['p99_ms'] or '-':>9}{row['errors']:>8}"
        )
    lines.append(
        f"Error rate {summary['error_rate_percent']}% (statuses in the JSON report)."
    )
    if pauses:
        lines.append(
            f"INVALID: the laptop or generator paused for {sum(pauses)} seconds "
            "(standby?); these latencies are not a measurement. Rerun."
        )
    if not finished:
        lines.append(
            "INVALID: the run did not finish within 3 minutes of its end; requests "
            "still open were cancelled. These figures are not a measurement."
        )
    text = "\n".join(lines)
    (REPORTS / f"{stamp}.txt").write_text(text + "\n", encoding="utf-8")
    print(text, flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    seeding = commands.add_parser("seed")
    seeding.add_argument("--listings", type=int, default=600)
    seeding.add_argument("--tenants", type=int, default=650)
    seeding.add_argument("--workers", type=int, default=4)
    part = commands.add_parser("seed-part")
    for name in ("part", "first", "count", "tenant_first", "tenant_last"):
        part.add_argument(name, type=int)
    serving = commands.add_parser("serve")
    serving.add_argument("--processes", type=int, default=API_PROCESSES)
    adding = commands.add_parser("add-tenants")
    adding.add_argument("--count", type=int, default=200)
    running = commands.add_parser("run")
    running.add_argument("--minutes", type=float, default=15)
    running.add_argument("--ramp", type=float, default=2)
    running.add_argument("--reads", type=float, default=50)
    running.add_argument("--writes", type=float, default=5)
    arguments = parser.parse_args()
    with keep_awake() as awake:
        if not awake and arguments.command != "seed-part":
            print("Could not ask Windows to stay awake; keep the laptop active.")
        return short_failure(lambda: command(arguments))


def short_failure(run) -> int:
    """Run a command; on failure print one plain line, never the raw trace.

    Database-driver tracebacks can expose connection details and passwords
    (AGENTS.md), so no exception text is printed (decision 184).
    """
    try:
        return run()
    except ConnectionRefusedError:
        print(
            "The project database is not running. Start it with: "
            "python scripts/dev_database.py start",
            file=sys.stderr,
        )
    except Exception as error:  # noqa: BLE001 - deliberately short, redacted report
        print(
            f"Stopped because of a {type(error).__name__}. Details are not printed "
            "because database errors can contain passwords. Check that the project "
            "database is running (python scripts/dev_database.py status).",
            file=sys.stderr,
        )
    return 1


def command(arguments) -> int:
    load_backend()
    if arguments.command == "seed":
        seed(arguments.listings, arguments.tenants, arguments.workers)
    elif arguments.command == "seed-part":
        asyncio.run(
            seed_part(
                arguments.part,
                arguments.first,
                arguments.count,
                range(arguments.tenant_first, arguments.tenant_last),
            )
        )
    elif arguments.command == "add-tenants":
        asyncio.run(add_tenants(arguments.count))
    elif arguments.command == "serve":
        serve(arguments.processes)
    else:
        return asyncio.run(
            run(arguments.minutes, arguments.ramp, arguments.reads, arguments.writes)
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
