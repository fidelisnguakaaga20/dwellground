"""Decision 243: renters who saved a house hear when it is rented, taken off or re-priced.

Only the people who saved the house are told, inside the owner's own transaction; the owner
never learns who saved it. Repeats wait behind an unread notice for the same house, so an
owner editing the rent several times sends one notice until the renter reads it.
"""

from sqlalchemy import select

from app.models.owner_listing import OwnerListing
from app.models.saved_listing import SavedListing
from app.services import notice

SAVED_PAGE = "/account/saved-listings"


async def is_listed(database, property_id) -> bool:
    head = await database.get(OwnerListing, property_id)
    return head is not None and head.state == "listed"


async def tell_savers(database, property_id, owner_id, kind) -> int:
    link = SAVED_PAGE if kind == "saved_gone" else f"/listings/{property_id}"
    savers = (
        await database.scalars(
            select(SavedListing.user_id).where(
                SavedListing.property_id == property_id, SavedListing.user_id != owner_id
            )
        )
    ).all()
    sent = 0
    for user_id in savers:
        sent += await notice.notify(database, user_id, kind, link, collapse=True)
    return sent
