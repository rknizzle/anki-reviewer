"""The HTTP side: the endpoints in the Protocol section of docs/design.md."""

import hmac
import logging
import time

from flask import Flask, jsonify, request, send_file
from werkzeug.exceptions import HTTPException, RequestedRangeNotSatisfiable

from server.ankiweb import AnkiWeb
from server.bundles import MANIFEST, PACK, Bundles
from server.collection import open_collection
from server.config import Config
from server.errors import BadRequest, NotFound, ServerError, Unauthorized
from server.queue import count_due
from server.reviews import apply_upload, parse_upload

log = logging.getLogger(__name__)

MAX_BODY_BYTES = 1024 * 1024  # 200 reviews are about 50 kB
MAX_CARDS = 200


def create_app(config: Config) -> Flask:
    if not config.access_key:
        raise ValueError("The server needs an access key")
    # No static folder: it would show files to anyone on the network.
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES
    ankiweb = AnkiWeb(config)
    bundles = Bundles(config, ankiweb)

    @app.before_request
    def check_key():
        # Runs for every request, even ones with no route, so a new endpoint can't forget it.
        scheme, _, key = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(key.strip().encode(), config.access_key.encode()):
            raise Unauthorized("The access key is missing or wrong.")

    @app.get("/api/v1/status")
    def status():
        with open_collection(config.collection_dir) as col:
            due = count_due(col, config.decks)
        state, message = ankiweb.status()
        return jsonify(server_time_ms=int(time.time() * 1000), due=due, ankiweb=state, message=message)

    @app.post("/api/v1/reviews")
    def upload_reviews():
        upload = parse_upload(_json_body())
        return jsonify(results=apply_upload(config.collection_dir, upload, ankiweb))

    @app.post("/api/v1/bundles")
    def make_bundle():
        body = _json_body()
        limit = body.get("limit") if isinstance(body, dict) else None
        if type(limit) is not int or not 1 <= limit <= MAX_CARDS:
            raise BadRequest(f"limit must be a whole number from 1 to {MAX_CARDS}.")
        return jsonify(bundle_id=bundles.start(limit), status="building"), 202

    @app.get("/api/v1/bundles/<bundle_id>")
    def bundle_status(bundle_id):
        return jsonify(bundles.status(bundle_id))

    @app.get("/api/v1/bundles/<bundle_id>/manifest")
    def bundle_manifest(bundle_id):
        return _send(bundles.file(bundle_id, MANIFEST), "application/json")

    @app.get("/api/v1/bundles/<bundle_id>/pack")
    def bundle_pack(bundle_id):
        path = bundles.file(bundle_id, PACK)
        # Flask ignores Range on an empty file, which is what a bundle with no cards has.
        if "Range" in request.headers and path.exists() and path.stat().st_size == 0:
            raise RequestedRangeNotSatisfiable()
        return _send(path, "application/octet-stream")

    @app.errorhandler(ServerError)
    def server_error(error):
        if error.status == 500:
            log.error("%s %s: %s", request.method, request.path, error)
        return _error(error)

    @app.errorhandler(RequestedRangeNotSatisfiable)
    def bad_range(_error_raised):
        return jsonify(error="bad_range", message="The pack is shorter than that."), 416

    @app.errorhandler(HTTPException)
    def http_error(error):
        # Flask's own errors: the protocol only has these two.
        if error.code in (404, 405):
            return _error(NotFound("There is nothing at that address."))
        if 400 <= error.code < 500:
            return _error(BadRequest("The request is badly formed."))
        return _error(ServerError("Something went wrong on the server."))

    @app.errorhandler(Exception)
    def unexpected(_error_raised):
        log.exception("%s %s failed", request.method, request.path)
        return _error(ServerError("Something went wrong on the server. Its log says what."))

    return app


def _error(error: ServerError):
    return jsonify(error=error.code, message=str(error)), error.status


def _json_body() -> object:
    try:
        return request.get_json(force=True)
    except RecursionError as error:
        raise BadRequest("The request is badly formed.") from error


def _send(path, mimetype: str):
    try:
        return send_file(path, mimetype=mimetype, conditional=True)
    except FileNotFoundError as error:  # deleted a moment ago
        raise NotFound("There is no such bundle. It may have been deleted.") from error
