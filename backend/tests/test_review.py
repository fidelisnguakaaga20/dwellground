import uuid

import pytest
from pydantic import ValidationError

from app.models.property import Property
from app.schemas.review import ReviewMutation
from app.services.review import digest_context, property_issues


def test_known_zero_rooms_are_distinct_from_unknown():
    parent = Property(
        property_type="flat",
        bedrooms=0,
        bathrooms=0,
        furnishing="unfurnished",
        area_description="Fictional area",
        description="Synthetic unit",
        private_address="Fictional address",
    )
    assert property_issues(parent) == []
    # Decision 244: the house description is optional; the street is not.
    parent.description = None
    assert property_issues(parent) == []
    parent.area_description = None
    assert property_issues(parent) == ["Enter the public area description."]
    parent.area_description = "Fictional area"
    parent.bedrooms = None
    assert property_issues(parent) == ["Record the number of bedrooms."]


def test_context_is_stable_for_key_order_but_changes_for_versions_and_selected_media():
    first = {"property": str(uuid.uuid4()), "version": 1, "photos": []}
    assert digest_context(first) == digest_context(dict(reversed(list(first.items()))))
    assert digest_context(first) != digest_context({**first, "version": 2})
    assert digest_context(first) != digest_context({**first, "photos": [["photo", 1, 2]]})


@pytest.mark.parametrize(
    "extra",
    [
        {"expected_version": True},
        {"expected_context": "A" * 64},
        {"expected_context": "x"},
        {"state": "approved"},
    ],
)
def test_strict_versions_and_context_no_client_approval(extra):
    with pytest.raises(ValidationError):
        ReviewMutation.model_validate(
            {"expected_version": 0, "expected_context": "a" * 64, **extra}
        )
