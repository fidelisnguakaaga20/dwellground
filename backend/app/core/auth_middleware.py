"""Enforce browser origins, media types, bounded input, and non-cacheable auth responses."""

import re

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings

MAX_AUTH_BODY = 16 * 1024
GOOGLE_CALLBACK_PATH = "/api/v1/auth/google/callback"
PHOTO_UPLOAD_PATH = re.compile(
    r"/api/v1/landlord/properties/[a-fA-F0-9-]{36}/photos/[a-fA-F0-9-]{36}/upload"
)
EVIDENCE_UPLOAD_PATH = re.compile(
    r"/api/v1/landlord/properties/[a-fA-F0-9-]{36}/evidence/"
    r"(?:identity|letting_authority)/[a-fA-F0-9-]{36}/upload"
)
VISIT_PHOTO_UPLOAD_PATH = re.compile(
    r"/api/v1/auth/visit-photos/[a-fA-F0-9-]{36}/[0-9]{1,3}/[a-fA-F0-9-]{36}/upload"
)


class AuthSecurityMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(
            ("/api/v1/auth/", "/api/v1/landlord/", "/api/v1/areas", "/api/v1/listings")
        ):
            await self.app(scope, receive, send)
            return

        async def no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers = [
                    (key, value) for key, value in headers if key.lower() != b"cache-control"
                ]
                headers.extend(
                    [
                        (b"cache-control", b"no-store, private"),
                        (b"pragma", b"no-cache"),
                        (b"x-content-type-options", b"nosniff"),
                    ]
                )
                message["headers"] = headers
            await send(message)

        async def deny(status: int, detail: str) -> None:
            await JSONResponse({"detail": detail}, status_code=status)(scope, receive, no_store)

        headers = {key.lower(): value for key, value in scope["headers"]}
        # Google sends the browser back here from accounts.google.com, so this one GET is
        # cross-site by design. Its single-use state, the Lax state cookie, PKCE and the
        # nonce protect it; every other auth path still refuses cross-site requests.
        google_return = scope["method"] == "GET" and scope["path"] == GOOGLE_CALLBACK_PATH
        if not google_return and headers.get(b"sec-fetch-site", b"") in {
            b"cross-site",
            b"same-site",
        }:
            await deny(403, "Cross-origin authentication requests are not allowed.")
            return
        if scope["method"] == "POST":
            binary_upload = any(
                pattern.fullmatch(scope["path"]) is not None
                for pattern in (PHOTO_UPLOAD_PATH, EVIDENCE_UPLOAD_PATH, VISIT_PHOTO_UPLOAD_PATH)
            )
            origin = headers.get(b"origin", b"").decode("latin-1")
            if origin not in self.settings.auth_allowed_origins:
                await deny(403, "An allowed Origin is required.")
                return
            content_type = (
                headers.get(b"content-type", b"").decode("latin-1").split(";", 1)[0].lower()
            )
            if content_type != (
                "application/octet-stream" if binary_upload else "application/json"
            ):
                await deny(415, "Authentication requests require application/json.")
                return
            try:
                length = int(headers.get(b"content-length", b"0"))
                if length < 0:
                    raise ValueError
            except ValueError:
                await deny(400, "Invalid request length.")
                return
            if length > (10 * 1024 * 1024 if binary_upload else MAX_AUTH_BODY):
                await deny(413, "Authentication request is too large.")
                return
            if binary_upload:
                # The upload handler authorizes before reading and bounds the actual
                # stream, including requests without/trustworthy Content-Length.
                await self.app(scope, receive, no_store)
                return
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > MAX_AUTH_BODY:
                    await deny(413, "Authentication request is too large.")
                    return
                if not message.get("more_body", False):
                    break
            consumed = False

            async def buffered_receive() -> Message:
                nonlocal consumed
                if not consumed:
                    consumed = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            await self.app(scope, buffered_receive, no_store)
            return
        await self.app(scope, receive, no_store)
