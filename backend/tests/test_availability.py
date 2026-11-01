import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.models.availability import RentalAvailability
from app.models.property import Property
from app.models.rental import RentalOffer
from app.services.availability import detail

NOW = datetime(2026, 10, 27, tzinfo=UTC)


def records(state="available"):
    parent = Property(id=uuid.uuid4(), version=3, state="draft")
    offer = RentalOffer(id=uuid.uuid4(), property_id=parent.id, version=2, state="draft")
    row = RentalAvailability(
        offer_id=offer.id,
        state=state,
        version=1,
        property_version=3,
        offer_version=2,
        declared_at=NOW,
        expires_at=NOW + timedelta(days=7) if state == "available" else None,
    )
    return parent, offer, row


@pytest.mark.parametrize(
    ("offset", "fresh"),
    [(-1, False), (0, True), (604799.999999, True), (604800, False), (604801, False)],
)
def test_exact_server_expiry_and_future_clock_fail_closed(offset, fresh):
    parent, offer, row = records()
    result = detail(parent, offer, row, NOW + timedelta(seconds=offset))
    assert result.fresh is fresh
    assert result.effective_state == ("available" if fresh else "unknown")
    assert row.state == "available" and row.version == 1  # Reads never renew or mutate.


@pytest.mark.parametrize("target", ["property", "offer"])
def test_material_version_changes_invalidate_available_declaration(target):
    parent, offer, row = records()
    if target == "property":
        parent.version += 1
    else:
        offer.version += 1
    result = detail(parent, offer, row, NOW)
    assert result.reason == "changed" and not result.fresh and result.effective_state == "unknown"


@pytest.mark.parametrize("state", ["pending", "rented", "withdrawn"])
def test_nonavailable_states_never_resurrect_on_expiry_or_edit(state):
    parent, offer, row = records(state)
    parent.version += 1
    result = detail(parent, offer, row, NOW + timedelta(days=100))
    assert result.effective_state == state and not result.fresh and result.reason == "not_available"


def test_missing_and_archived_never_available():
    parent, offer, row = records()
    assert detail(parent, None, None, NOW).can_update is False
    assert detail(parent, offer, None, NOW).reason == "not_confirmed"
    parent.state = "archived"
    result = detail(parent, offer, row, NOW)
    assert result.reason == "archived" and result.effective_state == "withdrawn"
    assert not result.can_update and not result.fresh


@pytest.mark.parametrize("days", [0, 31])
def test_policy_bounds(days):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, rental_availability_days=days)


def test_persisted_deadline_does_not_change_when_policy_changes():
    parent, offer, row = records()
    assert Settings(_env_file=None, rental_availability_days=1).rental_availability_days == 1
    assert detail(parent, offer, row, NOW + timedelta(days=2)).fresh
