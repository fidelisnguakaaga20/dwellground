"""Authoritative integer-kobo arithmetic and atomic private-offer lifecycle."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.property import Property
from app.models.rental import RentalCharge, RentalEvent, RentalOffer
from app.schemas.rental import (
    STANDARD_CATEGORIES,
    ChargeInput,
    CostBreakdown,
    RentalDetail,
    RentalTerms,
)
from app.services.availability import withdraw


def calculate(terms: RentalTerms) -> CostBreakdown:
    issues: list[str] = []
    rent = terms.rent_amount_kobo
    annual = (
        None
        if rent is None or terms.rent_period is None
        else rent * (12 if terms.rent_period == "month" else 1)
    )
    upfront = None
    if rent is None:
        issues.append("Enter the rent amount.")
    if terms.rent_period is None:
        issues.append("Choose the rent period.")
    if terms.upfront_periods is None:
        issues.append("Enter the required upfront rent periods.")
    if rent is not None and terms.rent_period is not None and terms.upfront_periods is not None:
        upfront = rent * terms.upfront_periods
    categories = {charge.category for charge in terms.charges}
    for category in STANDARD_CATEGORIES:
        if category not in categories:
            issues.append(f"Disclose {category.replace('_', ' ')} or explicitly record no charge.")
    if terms.no_other_mandatory_charges is None:
        issues.append("Declare whether other mandatory charges exist.")
    if terms.no_other_mandatory_charges is False and not any(
        c.category == "other" and c.mandatory for c in terms.charges
    ):
        issues.append("Name and disclose the other mandatory charges.")
    mandatory_total = refundable = optional_total = 0
    optional_known = True
    for index, charge in enumerate(terms.charges, start=1):
        due = charge.due_before_move_in_kobo
        if not charge.mandatory:
            if due is None:
                optional_known = False
            else:
                optional_total += due
            continue
        label = f"Charge {index}"
        for value, field in (
            (charge.amount_kobo, "amount"),
            (due, "amount due before move-in"),
            (charge.refundability, "refundability"),
            (charge.frequency, "frequency"),
            (charge.receiving_party, "receiving party"),
        ):
            if value is None:
                issues.append(f"{label}: disclose the {field}.")
        if charge.refundability == "refundable" and not charge.refund_conditions:
            issues.append(f"{label}: disclose refund conditions.")
        if charge.amount_kobo is not None and due is not None:
            if due < charge.amount_kobo and not charge.payment_conditions:
                issues.append(f"{label}: disclose when the remaining amount is payable.")
        if due is not None:
            mandatory_total += due
            if charge.refundability == "refundable":
                refundable += due
    complete = not issues
    return CostBreakdown(
        annual_equivalent_rent_kobo=annual,
        required_upfront_rent_kobo=upfront,
        mandatory_non_rent_upfront_kobo=mandatory_total if complete else None,
        required_refundable_deposits_kobo=refundable if complete else None,
        optional_upfront_kobo=optional_total if optional_known else None,
        total_mandatory_move_in_kobo=upfront + mandatory_total if complete else None,
        complete=complete,
        issues=issues,
    )


def record_event(database: AsyncSession, offer: RentalOffer, user: User, action: str):
    database.add(
        RentalEvent(offer_id=offer.id, actor_user_id=user.id, action=action, version=offer.version)
    )


async def archive_property_offer(database: AsyncSession, property_record: Property, user: User):
    offer = await database.scalar(
        select(RentalOffer)
        .where(
            RentalOffer.property_id == property_record.id,
            RentalOffer.state == "draft",
        )
        .with_for_update()
    )
    if offer is not None:
        offer.state = "archived"
        offer.version += 1
        offer.updated_at = datetime.now(UTC)
        record_event(database, offer, user, "archived")
        await withdraw(database, property_record, offer, user)


async def detail(database: AsyncSession, offer: RentalOffer) -> RentalDetail:
    rows = (
        await database.scalars(
            select(RentalCharge)
            .where(
                RentalCharge.offer_id == offer.id,
            )
            .order_by(RentalCharge.position)
        )
    ).all()
    terms = RentalTerms(
        **{name: getattr(offer, name) for name in RentalTerms.model_fields if name != "charges"},
        charges=[
            ChargeInput(**{name: getattr(row, name) for name in ChargeInput.model_fields})
            for row in rows
        ],
    )
    return RentalDetail(
        **terms.model_dump(),
        id=offer.id,
        property_id=offer.property_id,
        state=offer.state,
        version=offer.version,
        created_at=offer.created_at,
        updated_at=offer.updated_at,
        costs=calculate(terms),
    )
