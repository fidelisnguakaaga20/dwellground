import pytest
from pydantic import ValidationError

from app.schemas.rental import MAX_KOBO, ChargeInput, RentalTerms
from app.services.rental import calculate
from tests.rental_fixtures import charge, example


def test_srs_example_counts_refundable_deposit_once_and_excludes_optional_items():
    values = example()
    values["charges"].append(charge(amount=5_000_000, mandatory=False))
    result = calculate(RentalTerms(**values))
    assert result.complete and result.total_mandatory_move_in_kobo == 235_000_000
    assert result.required_upfront_rent_kobo == result.annual_equivalent_rent_kobo == 200_000_000
    assert result.mandatory_non_rent_upfront_kobo == 35_000_000
    assert result.required_refundable_deposits_kobo == 10_000_000
    assert result.optional_upfront_kobo == 5_000_000 and result.agency_charge_kobo == 0


def test_monthly_rent_and_partial_recurring_charge_are_not_double_counted():
    values = example()
    values.update(rent_amount_kobo=100_001, rent_period="month", upfront_periods=12)
    values["charges"][1].update(
        amount_kobo=60_000_000,
        due_before_move_in_kobo=20_000_000,
        frequency="yearly",
        payment_conditions="Balance due after six months.",
    )
    result = calculate(RentalTerms(**values))
    assert result.complete and result.required_upfront_rent_kobo == 1_200_012
    assert result.annual_equivalent_rent_kobo == 1_200_012
    assert result.total_mandatory_move_in_kobo == 36_200_012


@pytest.mark.parametrize(
    "field",
    [
        "amount_kobo",
        "due_before_move_in_kobo",
        "refundability",
        "frequency",
        "receiving_party",
        "refund_conditions",
    ],
)
def test_unknown_mandatory_charge_details_never_become_a_complete_zero(field):
    values = example()
    values["charges"][0][field] = None
    result = calculate(RentalTerms(**values))
    assert not result.complete and result.total_mandatory_move_in_kobo is None and result.issues


def test_missing_categories_and_other_charge_declaration_block_complete_total():
    result = calculate(RentalTerms())
    assert not result.complete and result.total_mandatory_move_in_kobo is None
    values = example()
    values["charges"].pop()
    assert not calculate(RentalTerms(**values)).complete
    values = example()
    values["no_other_mandatory_charges"] = False
    assert not calculate(RentalTerms(**values)).complete
    values["charges"].append(charge(purpose="Synthetic required cleaning", amount=100))
    assert calculate(RentalTerms(**values)).total_mandatory_move_in_kobo == 235_000_100


def test_explicit_zero_and_unknown_optional_amounts_are_distinct():
    values = example()
    values["charges"].append(charge(amount=None, due_before_move_in_kobo=None, mandatory=False))
    result = calculate(RentalTerms(**values))
    assert result.complete and result.total_mandatory_move_in_kobo == 235_000_000
    assert result.optional_upfront_kobo is None
    values["charges"][-1].update(amount_kobo=0, due_before_move_in_kobo=0)
    assert calculate(RentalTerms(**values)).optional_upfront_kobo == 0


def test_large_kobo_values_remain_exact_and_safe_for_browser_integer_transport():
    values = example()
    values.update(
        rent_amount_kobo=MAX_KOBO,
        rent_period="month",
        upfront_periods=24,
        no_other_mandatory_charges=False,
    )
    values["charges"] = [
        charge(category=c, purpose=f"Expense {i}", amount=MAX_KOBO)
        for i, c in enumerate(
            ["caution_deposit", "service", "agreement", "estate", "utility_deposit"]
            + ["other"] * 15
        )
    ]
    result = calculate(RentalTerms(**values))
    assert result.complete and result.total_mandatory_move_in_kobo == 44 * MAX_KOBO < 2**53


@pytest.mark.parametrize(
    "fields",
    [
        {"amount_kobo": -1},
        {"amount_kobo": 1.5},
        {"amount_kobo": True},
        {"amount_kobo": MAX_KOBO + 1},
        {"currency": "USD"},
        {"category": "agency"},
        {"purpose": "Agency fee"},
        {"purpose": "Rent"},
        {"amount_kobo": 100, "due_before_move_in_kobo": 101},
    ],
)
def test_invalid_money_and_reserved_charges_are_rejected(fields):
    with pytest.raises(ValidationError):
        ChargeInput(**{**charge(), **fields})


def test_duplicate_purposes_and_contradictory_other_declarations_are_rejected():
    values = example()
    values["charges"].append({**values["charges"][0], "purpose": "  CAUTION   DEPOSIT "})
    with pytest.raises(ValidationError):
        RentalTerms(**values)
    values = example()
    values["charges"].append(charge(amount=1))
    with pytest.raises(ValidationError):
        RentalTerms(**values)


def test_partial_amount_without_payment_conditions_is_incomplete():
    values = example()
    values["charges"][1]["due_before_move_in_kobo"] = 1
    assert not calculate(RentalTerms(**values)).complete
