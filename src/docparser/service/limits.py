"""A cap on request bodies, checked before any of the body is read. The upload route checks the file's own size too;
this stops a large body from being spooled to disk first."""

import json

MAX_UPLOAD = 25 * 1024 * 1024
UPLOAD_BODY = MAX_UPLOAD + 1024 * 1024  # the file plus the multipart headers
OTHER_BODY = 1024 * 1024


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            return await self.app(scope, receive, send)
        limit = UPLOAD_BODY if scope["path"] == "/api/files" else OTHER_BODY
        headers = dict(scope["headers"])
        length = headers.get(b"content-length")
        if length is None:
            if b"transfer-encoding" in headers:  # a streamed body of unknown size
                return await _refuse(send, 411, "a request body needs a Content-Length")
            return await self.app(scope, receive, send)  # no body
        if not length.isdigit():
            return await _refuse(send, 400, "a bad Content-Length")
        if int(length) > limit:
            return await _refuse(send, 413, "a file is at most 25 MB")
        return await self.app(scope, receive, send)


async def _refuse(send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})
