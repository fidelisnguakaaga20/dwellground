"""Owner-only rental draft terms and exact cost disclosures; never publication."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import delete, select

from app.models.rental import RentalCharge, RentalOffer
from app.schemas.rental import RentalResult, RentalSave
from app.services import saved_updates
from app.services.auth import lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import owned, write_limits
from app.services.rental import detail, record_event

router = APIRouter(prefix="/landlord/properties", tags=["private rental terms and costs"])


@router.get("/{property_id}/rental-offer", response_model=RentalResult)
async def read_offer(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        property_record = await owned(database, context.user, property_id)
        query = select(RentalOffer).where(RentalOffer.property_id == property_id)
        if property_record.state != "archived":
            query = query.where(RentalOffer.state == "draft")
        offer = await database.scalar(
            query.order_by(RentalOffer.created_at.desc(), RentalOffer.id).limit(1)
        )
        return RentalResult(offer=await detail(database, offer) if offer is not None else None)


@router.post("/{property_id}/rental-offer", response_model=RentalResult)
async def save_offer(property_id: uuid.UUID, payload: RentalSave, request: Request):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        property_record = await owned(database, context.user, property_id)
        if property_record.state != "draft":
            raise HTTPException(
                409, "This property is archived. Its rental terms cannot be edited."
            )
        offer = await database.scalar(
            select(RentalOffer)
            .where(
                RentalOffer.property_id == property_id,
                RentalOffer.state == "draft",
            )
            .with_for_update()
        )
        values = payload.model_dump(exclude={"expected_version", "charges"})
        if offer is None:
            if payload.expected_version != 0:
                raise HTTPException(409, "Rental offer changed. Reload the current terms.")
            offer = RentalOffer(property_id=property_id, **values)
            database.add(offer)
            await database.flush()
            action = "created"
        else:
            if payload.expected_version != offer.version:
                raise HTTPException(409, "Rental offer changed. Reload before saving.")
            old_rent = (offer.rent_amount_kobo, offer.rent_period)
            for name, value in values.items():
                setattr(offer, name, value)
            offer.version += 1
            offer.updated_at = datetime.now(UTC)
            action = "updated"
        await database.execute(delete(RentalCharge).where(RentalCharge.offer_id == offer.id))
        for position, charge in enumerate(payload.charges):
            database.add(RentalCharge(offer_id=offer.id, position=position, **charge.model_dump()))
        record_event(database, offer, context.user, action)
        await database.flush()
        # Decision 243: renters who saved a live house hear that its rent changed.
        if (
            action == "updated"
            and old_rent != (offer.rent_amount_kobo, offer.rent_period)
            and await saved_updates.is_listed(database, property_id)
        ):
            await saved_updates.tell_savers(
                database, property_id, property_record.owner_id, "saved_new_rent"
            )
        return RentalResult(offer=await detail(database, offer))
