"""Decision 219: owner text is public only without contact details."""

import pytest

from app.services.public_listing import public_text


@pytest.mark.parametrize(
    "text",
    [
        "Call 0803 123 4567 for a viewing",
        "WhatsApp +234 803 123 4567",
        "Email owner@example.com",
        "See www.example.com",
        "Photos at https://example.com/house",
        "Follow @houseowner",
        "Visit fakehouses.ng today",
    ],
)
def test_text_with_contact_details_stays_private(text):
    assert public_text(text) is None


def test_plain_text_is_kept_tidy():
    assert public_text("  Newly painted,​ tiled   floors\n\n\nPrepaid meter ") == (
        "Newly painted, tiled floors\nPrepaid meter"
    )
    assert public_text("2 bedrooms and 3 toilets near Gwarinpa market") == (
        "2 bedrooms and 3 toilets near Gwarinpa market"
    )


@pytest.mark.parametrize("text", [None, "", "   ", "\n​\n"])
def test_empty_text_shows_nothing(text):
    assert public_text(text) is None
