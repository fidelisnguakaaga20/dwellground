"""Explicit capabilities with no automatic administrator-to-founder inheritance."""

from app.core.auth_security import secret_hash
from app.models.auth import ROLE_VALUES, STAFF_ROLES


def role_fingerprint(roles: list[str]) -> str:
    return secret_hash("dwellground-roles-v1:" + ",".join(sorted(set(roles))))


def is_staff(roles: list[str]) -> bool:
    return bool(set(roles) & STAFF_ROLES)


def permissions_for(roles: list[str]) -> set[str]:
    if not roles or not set(roles) <= set(ROLE_VALUES):
        return set()
    result = {"account:own"}
    if "landlord" in roles and not is_staff(roles):
        result.add("properties:own")
    if is_staff(roles):
        result.add("staff:access")
    if set(roles) & {"administrator", "privileged_administrator"}:
        result.add("auth_audit:read")
        result.add("ordinary_accounts:manage")
        result.add("listing_review:triage")
        result.add("verification:assign")
    if set(roles) == {"property_verifier"}:
        result.add("verification:respond")
        result.add("field_visits:propose")
        result.add("verification_findings:write")
        result.add("visit_photos:submit")
    if set(roles) in ({"administrator"}, {"property_verifier"}):
        result.update({"photo_review:read", "evidence:read"})
        result.add("visit_photos:read")
        result.add("verification_compensation:access")
    if set(roles) == {"administrator"}:
        result.add("area_observations:review")
        result.add("verification_findings:review")
        result.add("listings:approve")
        result.add("reports:moderate")
        result.add("notifications:operate")
    if "tenant" in roles and not is_staff(roles):
        result.add("area_corrections:submit")
        result.add("listings:save")
        result.add("enquiries:ask")
        result.add("viewings:request")
    if set(roles) == {"field_reporter"}:
        result.add("area_observations:submit")
    if "privileged_administrator" in roles:
        result.add("geography:manage")
    if set(roles) == {"privileged_administrator"}:
        result.add("pilot:manage")
        result.add("evidence_policy:manage")
        result.add("staff:manage")
    # Founder-private is an explicit capability, never implied by admin rank.
    if "founder_private" in roles:
        result.add("founder:private")
    return result
