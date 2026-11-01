"""Owner-only unscanned quarantine. Intake is available only in the guarded test harness."""

import uuid

from anyio import WouldBlock, fail_after, to_thread
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select, text
from starlette.requests import ClientDisconnect

from app.models.evidence import EvidenceDocument
from app.models.evidence_scan import EvidenceScanJob
from app.schemas.evidence import EvidenceDetail, EvidenceList, EvidenceRemove, Purpose
from app.services import evidence
from app.services.auth import enforce_limits, lookup_session, require_csrf, session_factory
from app.services.mfa import require_permission
from app.services.property import owned, write_limits

router = APIRouter(prefix="/landlord/properties", tags=["private evidence quarantine"])


@router.get("/{property_id}/evidence", response_model=EvidenceList)
async def list_evidence(property_id: uuid.UUID, request: Request):
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await lookup_session(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        digest, policy = await evidence.binding(
            database, context.user, parent, request.app.state.settings
        )
        rows = (
            await database.scalars(
                select(EvidenceDocument)
                .where(EvidenceDocument.property_id == property_id)
                .order_by(EvidenceDocument.created_at, EvidenceDocument.id)
            )
        ).all()
        synthetic = await evidence.synthetic_runtime(database, request.app.state.settings)
        available = (
            synthetic
            and parent.state == "draft"
            and evidence.policy_current(policy)
            and context.user.email_verified_at is not None
            and context.user.email.rsplit("@", 1)[-1]
            in {"example.com", "example.net", "example.org"}
        )
        items = [
            await evidence.scan_detail(
                database, row, parent, digest, policy, request.app.state.settings
            )
            for row in rows
        ]
        from app.services.evidence_scan import current

        # All later job/receipt reads must finish before the last deadline checks.
        for row, item in zip(rows, items, strict=True):
            item.binding_current = current(row, parent, digest, policy)
            if row.state == "quarantined" and not item.binding_current:
                item.scan_state = "stale"
                if item.derivative_state != "unavailable":
                    item.derivative_state = "stale"
                    item.derivative_pages = None
        return EvidenceList(
            items=items, synthetic_intake_available=available and evidence.policy_current(policy)
        )


@router.post(
    "/{property_id}/evidence/{purpose}/{request_id}/upload",
    response_model=EvidenceDetail,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def upload_evidence(
    property_id: uuid.UUID, purpose: Purpose, request_id: uuid.UUID, request: Request
):
    settings = request.app.state.settings
    factory = session_factory(request)
    async with factory() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        before_context, before_policy = await evidence.require_intake(
            database, context.user, parent, settings
        )
        before = before_context, before_policy.version
        owner_id = context.user.id
    await enforce_limits(
        factory, [("evidence-upload", str(owner_id), settings.evidence_upload_account_limit, 900)]
    )
    limiter = request.app.state.evidence_intake_limiter
    try:
        limiter.acquire_nowait()
    except WouldBlock:
        raise HTTPException(429, "Document intake is busy. Try again shortly.") from None
    path, committed, commit_attempted = None, False, False
    try:
        content = bytearray()
        try:
            with fail_after(30):
                async for chunk in request.stream():
                    if len(content) + len(chunk) > evidence.MAX_BYTES:
                        raise HTTPException(413, "Choose a document of at most 10 MiB.")
                    content.extend(chunk)
        except ClientDisconnect:
            raise HTTPException(400, "The document upload was interrupted.") from None
        except TimeoutError:
            raise HTTPException(408, "The document upload timed out.") from None
        try:
            metadata = await evidence.inspect_document(bytes(content))
        except TimeoutError:
            raise HTTPException(422, "Document validation exceeded its time limit.") from None
        async with factory() as database, database.begin():
            context = require_permission(await require_csrf(request, database), "properties:own")
            parent = await owned(database, context.user, property_id)
            digest, policy = await evidence.require_intake(database, context.user, parent, settings)
            if (digest, policy.version) != before:
                raise HTTPException(
                    409, "The document context changed. Reload before uploading again."
                )
            row = await database.scalar(
                select(EvidenceDocument).where(
                    EvidenceDocument.property_id == property_id,
                    EvidenceDocument.request_id == request_id,
                )
            )
            if row is not None:
                if (row.content_digest, row.purpose, row.context_digest, row.policy_version) != (
                    metadata["content_digest"],
                    purpose,
                    digest,
                    policy.version,
                ):
                    raise HTTPException(
                        409, "This request key was already bound to another document or context."
                    )
                return await evidence.scan_detail(database, row, parent, digest, policy, settings)
            total, selected = (
                await database.execute(
                    select(
                        func.count(),
                        func.count().filter(
                            (EvidenceDocument.state == "quarantined")
                            & (EvidenceDocument.purpose == purpose)
                        ),
                    ).where(EvidenceDocument.property_id == property_id)
                )
            ).one()
            if (
                total >= evidence.MAX_RETAINED
                or selected >= evidence.MAX_CURRENT_PER_PURPOSE
                or await evidence.retained_bytes(database, owner_id) + len(content)
                > settings.evidence_retained_bytes_limit
            ):
                raise HTTPException(409, "The local retained document limit has been reached.")
            # All physical file writers serialize after identity/context/policy locks.
            # Withdrawal does not delete files or take this storage lock.
            await database.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": evidence.STORAGE_LOCK}
            )
            row = EvidenceDocument(
                id=uuid.uuid4(),
                property_id=property_id,
                request_id=request_id,
                purpose=purpose,
                context_digest=digest,
                policy_version=policy.version,
                **metadata,
            )
            database.add(row)
            await database.flush()
            path = await to_thread.run_sync(
                evidence.store_original, settings, row.id, bytes(content)
            )
            evidence.event(database, row, context.user, "uploaded")
            database.add(EvidenceScanJob(document_id=row.id, document_version=row.version))
            await database.flush()
            if not evidence.policy_current(policy):
                raise HTTPException(409, "The evidence policy expired during intake.")
            result = await evidence.scan_detail(database, row, parent, digest, policy, settings)
            commit_attempted = True
        committed = True
        return result
    finally:
        limiter.release()
        if path is not None and not committed and not commit_attempted:
            await to_thread.run_sync(path.unlink, True)


@router.post("/{property_id}/evidence/{document_id}/remove", response_model=EvidenceDetail)
async def remove_evidence(
    property_id: uuid.UUID, document_id: uuid.UUID, payload: EvidenceRemove, request: Request
):
    await write_limits(request)
    async with session_factory(request)() as database, database.begin():
        context = require_permission(await require_csrf(request, database), "properties:own")
        parent = await owned(database, context.user, property_id)
        digest, policy = await evidence.binding(
            database, context.user, parent, request.app.state.settings
        )
        row = await database.scalar(
            select(EvidenceDocument)
            .where(EvidenceDocument.id == document_id, EvidenceDocument.property_id == property_id)
            .with_for_update()
        )
        if row is None:
            raise HTTPException(404, "Document record not found.")
        if (
            parent.state != "draft"
            or row.state != "quarantined"
            or row.version != payload.expected_version
        ):
            raise HTTPException(409, "This document changed. Reload before removing it.")
        row.state = "removed"
        row.version += 1
        row.withdrawn_at = evidence.utc_now()
        evidence.event(database, row, context.user, "removed")
        from app.services.evidence_scan import cancel

        await cancel(database, row.id)
        await database.flush()
        return await evidence.scan_detail(
            database, row, parent, digest, policy, request.app.state.settings
        )
