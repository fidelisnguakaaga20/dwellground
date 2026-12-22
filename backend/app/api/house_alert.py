"""Renters' new-house alerts (decision 228)."""

import uuid

from fastapi import APIRouter, Request

from app.schemas.house_alert import HouseAlertInput, HouseAlertList
from app.services import enquiry, house_alert
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory

router = APIRouter(tags=["house alerts"])
OWN = "/auth/house-alerts"


async def own_write(request, operation):
    """Ordinary accounts only (never staff), with CSRF and a per-account write limit."""
    async with session_factory(request)() as database, database.begin():
        user_id = enquiry.participant(await require_csrf(request, database)).id
    limit = request.app.state.settings.house_alert_write_limit
    await enforce_limits(
        session_factory(request), [("house-alert-write", str(user_id), limit, 900)]
    )
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await require_csrf(request, database))
        return await operation(database, user)


@router.get(OWN, response_model=HouseAlertList)
async def my_alerts(request: Request):
    async with session_factory(request)() as database, database.begin():
        user = enquiry.participant(await lookup_session(request, database))
        return await house_alert.mine(database, user)


@router.post(OWN, response_model=HouseAlertList)
async def add_alert(payload: HouseAlertInput, request: Request):
    return await own_write(
        request, lambda database, user: house_alert.create(database, user, payload)
    )


@router.post(OWN + "/{alert_id}/remove", response_model=HouseAlertList)
async def remove_alert(alert_id: uuid.UUID, request: Request):
    return await own_write(
        request, lambda database, user: house_alert.remove(database, user, alert_id)
    )
