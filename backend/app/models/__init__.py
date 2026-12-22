"""Register only models authorized through the current batch."""

from app.models.area_observation import (
    AreaAssignment,
    AreaAssignmentEvent,
    AreaCorrection,
    AreaCorrectionEvent,
    AreaObservation,
    AreaObservationEvent,
)
from app.models.assignment import VerificationAssignment, VerificationAssignmentEvent
from app.models.auth import (
    AccountClosureRequest,
    AccountLifecycleEvent,
    AuthAuditLog,
    AuthChallenge,
    AuthRateLimit,
    AuthSession,
    MfaBackupCode,
    PhoneChallenge,
    StaffInvite,
    StaffMfa,
    User,
    UserRole,
)
from app.models.availability import AvailabilityEvent, RentalAvailability
from app.models.base import Base
from app.models.compensation import VerificationCompensation, VerificationCompensationEvent
from app.models.enquiry import ContactReveal, EnquiryMessage, ListingEnquiry
from app.models.evidence import EvidenceDocument, EvidenceEvent
from app.models.evidence_access import EvidenceAccessEvent, EvidenceAccessGrant
from app.models.evidence_policy import EvidencePolicyHead, EvidencePolicyRevision
from app.models.evidence_render import (
    EvidenceDerivativePage,
    EvidenceRenderAttempt,
    EvidenceRenderJob,
)
from app.models.evidence_scan import EvidenceScanAttempt, EvidenceScanJob
from app.models.field_visit import FieldVisitEvent, FieldVisitSchedule
from app.models.geography import GeographyNode, PropertyLocation, PropertyLocationEvent
from app.models.house_alert import HouseAlert
from app.models.listing_details import ListingDetails, ListingDetailsEvent
from app.models.media import MediaJob
from app.models.notice import Notice, NoticeDelivery, NotificationPreference
from app.models.owner_listing import OwnerListing, OwnerListingEvent
from app.models.photo import PhotoEvent, PropertyPhoto
from app.models.pilot import PilotHead, PilotRevision
from app.models.property import LandlordActivation, Property, PropertyEvent
from app.models.public_index import PublicListingChange, PublicListingRow
from app.models.publication import ListingPublication, ListingPublicationEvent
from app.models.rejection import ReviewRejection
from app.models.rental import RentalCharge, RentalEvent, RentalOffer
from app.models.report import (
    RentalOutcome,
    RentalOutcomeEvent,
    UserReport,
    UserReportEvent,
    ViewingFeedback,
)
from app.models.retention import MediaErasure, PropertyRetirement
from app.models.review import ListingReview, ReviewEvent
from app.models.saved_listing import SavedListing
from app.models.staff import StaffEvent
from app.models.stay_demand import StayDemandAnswer
from app.models.street_facts import StreetFactCheck, StreetFacts
from app.models.triage import ReviewChangeRequest
from app.models.verification_finding import VerificationFinding, VerificationFindingEvent
from app.models.viewing import Viewing, ViewingAddressReveal, ViewingEvent
from app.models.visit_photo import (
    VisitPhoto,
    VisitPhotoConsent,
    VisitPhotoConsentEvent,
    VisitPhotoEvent,
)
from app.models.visit_photo_access import VisitPhotoAccessEvent, VisitPhotoAccessGrant
from app.models.visit_photo_render import (
    VisitPhotoDerivative,
    VisitPhotoRenderAttempt,
    VisitPhotoRenderJob,
)
from app.models.visit_photo_scan import VisitPhotoScanAttempt, VisitPhotoScanJob

__all__ = [
    "MediaErasure",
    "PropertyRetirement",
    "AreaAssignment",
    "AreaAssignmentEvent",
    "AreaCorrection",
    "AreaCorrectionEvent",
    "AreaObservation",
    "AreaObservationEvent",
    "VisitPhotoAccessGrant",
    "VisitPhotoAccessEvent",
    "VisitPhotoDerivative",
    "VisitPhotoRenderAttempt",
    "VisitPhotoRenderJob",
    "VisitPhotoScanAttempt",
    "VisitPhotoScanJob",
    "VisitPhoto",
    "VisitPhotoConsent",
    "VisitPhotoConsentEvent",
    "VisitPhotoEvent",
    "Base",
    "ListingPublication",
    "ListingPublicationEvent",
    "SavedListing",
    "StayDemandAnswer",
    "StreetFactCheck",
    "StreetFacts",
    "ListingEnquiry",
    "EnquiryMessage",
    "ContactReveal",
    "Viewing",
    "ViewingEvent",
    "ViewingAddressReveal",
    "UserReport",
    "UserReportEvent",
    "RentalOutcome",
    "RentalOutcomeEvent",
    "ViewingFeedback",
    "Notice",
    "NoticeDelivery",
    "StaffEvent",
    "NotificationPreference",
    "VerificationCompensation",
    "VerificationCompensationEvent",
    "VerificationFinding",
    "VerificationFindingEvent",
    "FieldVisitEvent",
    "FieldVisitSchedule",
    "EvidenceAccessGrant",
    "EvidenceAccessEvent",
    "EvidenceDocument",
    "EvidenceEvent",
    "EvidencePolicyHead",
    "EvidencePolicyRevision",
    "EvidenceScanJob",
    "EvidenceScanAttempt",
    "EvidenceDerivativePage",
    "EvidenceRenderAttempt",
    "EvidenceRenderJob",
    "PilotHead",
    "PilotRevision",
    "VerificationAssignment",
    "VerificationAssignmentEvent",
    "User",
    "UserRole",
    "AuthSession",
    "AuthRateLimit",
    "AuthAuditLog",
    "AuthChallenge",
    "PhoneChallenge",
    "StaffInvite",
    "StaffMfa",
    "MfaBackupCode",
    "AccountClosureRequest",
    "AccountLifecycleEvent",
    "LandlordActivation",
    "Property",
    "PropertyEvent",
    "RentalOffer",
    "RentalCharge",
    "RentalEvent",
    "PropertyPhoto",
    "PhotoEvent",
    "OwnerListing",
    "OwnerListingEvent",
    "MediaJob",
    "RentalAvailability",
    "AvailabilityEvent",
    "ListingReview",
    "ReviewEvent",
    "ReviewRejection",
    "ListingDetails",
    "ListingDetailsEvent",
    "ReviewChangeRequest",
    "GeographyNode",
    "HouseAlert",
    "PropertyLocation",
    "PropertyLocationEvent",
    "PublicListingRow",
    "PublicListingChange",
]
