"""Errors the device is told about: the codes in the Errors table of docs/design.md."""


class ServerError(Exception):
    """An error with an HTTP status and a code. The message is sent to the device, so keep it plain."""

    status = 500
    code = "internal_error"


class BadRequest(ServerError):
    status = 400
    code = "bad_request"


class Unauthorized(ServerError):
    status = 401
    code = "unauthorized"


class NotFound(ServerError):
    status = 404
    code = "not_found"


class NotReady(ServerError):
    status = 409
    code = "not_ready"


class CollectionBusy(ServerError):
    status = 503
    code = "collection_busy"


class SyncFailed(ServerError):
    status = 503
    code = "sync_failed"


class NeedsAttention(ServerError):
    status = 503
    code = "needs_attention"
