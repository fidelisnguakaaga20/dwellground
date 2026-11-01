"""Synthetic SRS cost example, not market data or billing defaults."""

from app.schemas.rental import STANDARD_CATEGORIES


def charge(category="other", purpose="Synthetic optional help", amount=0, **extra):
    return {
        "category": category,
        "purpose": purpose,
        "amount_kobo": amount,
        "currency": "NGN",
        "mandatory": True,
        "refundability": "non_refundable",
        "frequency": "once",
        "due_before_move_in_kobo": amount,
        "receiving_party": "Synthetic owner",
        **extra,
    }


def example():
    amounts = [10_000_000, 20_000_000, 5_000_000, 0, 0]
    charges = [
        charge(category, category.replace("_", " "), amount)
        for category, amount in zip(STANDARD_CATEGORIES, amounts, strict=True)
    ]
    charges[0].update(
        refundability="refundable", refund_conditions="Subject to synthetic inspection."
    )
    return {
        "rent_amount_kobo": 200_000_000,
        "rent_period": "year",
        "upfront_periods": 1,
        "currency": "NGN",
        "available_from": "2026-11-01",
        "no_other_mandatory_charges": True,
        "charges": charges,
    }
