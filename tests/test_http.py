import json
import stat

import pytest
from conftest import KEY, now_ms, review

import sync_server
from server.app import create_app
from server.config import ConfigError, load_config

ENDPOINTS = [
    ("GET", "/api/v1/status"),
    ("POST", "/api/v1/reviews"),
    ("POST", "/api/v1/bundles"),
    ("GET", "/api/v1/bundles/b1"),
    ("GET", "/api/v1/bundles/b1/manifest"),
    ("GET", "/api/v1/bundles/b1/pack"),
    ("GET", "/nowhere"),
]


@pytest.mark.parametrize("method, path", ENDPOINTS)
@pytest.mark.parametrize("header", [None, "", KEY, f"Basic {KEY}", "Bearer", "Bearer ", "Bearer wrong", "Bearer é"])
def test_no_key_or_a_wrong_key_is_401(config, method, path, header):
    headers = {} if header is None else {"Authorization": header}
    reply = create_app(config).test_client().open(path, method=method, headers=headers)
    assert (reply.status_code, reply.json["error"]) == (401, "unauthorized")


def test_every_route_is_covered_and_none_serves_files(config):
    app = create_app(config)
    routes = {(m, r.rule) for r in app.url_map.iter_rules() for m in r.methods - {"HEAD", "OPTIONS"}}
    assert routes == {(m, p.replace("b1", "<bundle_id>")) for m, p in ENDPOINTS if p != "/nowhere"}


def test_media_and_old_endpoints_are_gone(anki, device):
    media = anki.folder / "collection.media"
    media.mkdir(exist_ok=True)
    (media / "a.png").write_bytes(b"x")
    for path in ("/a.png", "/static/a.png", "/internal/render_card?id=1&side=front", "/api/get_bundle"):
        reply = device.get(path)
        assert (reply.status_code, reply.json["error"]) == (404, "not_found")


def test_status(anki, device):
    anki.add_review_card()
    anki.add_new_card()
    body = device.get("/api/v1/status").json
    assert abs(body.pop("server_time_ms") - now_ms()) < 5000
    assert body == {"due": 2, "ankiweb": "off", "message": ""}


def test_everything_that_needs_the_collection_is_503_while_its_open_elsewhere(anki, device, record_bundle):
    card = anki.add_review_card()
    record_bundle([card])
    answer = review(card)
    with anki.open():
        for reply in (
            device.get("/api/v1/status"),
            device.post("/api/v1/bundles", {"limit": 10}),
            device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [answer]}),
        ):
            assert (reply.status_code, reply.json["error"]) == (503, "collection_busy")
            assert reply.json["message"]
    assert device.upload(answer) == [("applied", None)]


def test_a_missing_collection_is_an_error_and_isnt_created(anki, device):
    path = anki.folder / "collection.anki2"
    path.unlink()
    reply = device.get("/api/v1/status")
    assert (reply.status_code, reply.json["error"]) == (500, "internal_error")
    assert not path.exists()


@pytest.mark.parametrize("body", [None, [], {}, *({"limit": x} for x in (0, 201, -1, "5", 5.0, True, None))])
def test_a_bad_limit_is_400(device, body):
    reply = device.post("/api/v1/bundles", body)
    assert (reply.status_code, reply.json["error"]) == (400, "bad_request")


@pytest.mark.parametrize("data", [b"", b"{", b"\xff\xfe", b"[" * 100_000, b"x" * 2_000_000])
@pytest.mark.parametrize("path", ["/api/v1/reviews", "/api/v1/bundles"])
def test_a_body_that_isnt_json_is_400(config, path, data):
    client = create_app(config).test_client()
    reply = client.post(path, data=data, headers={"Authorization": f"Bearer {KEY}"})
    assert (reply.status_code, reply.json["error"]) == (400, "bad_request")


def test_range_requests(anki, device, fake_renderer):
    anki.add_review_card()
    path = f"/api/v1/bundles/{device.make_bundle()['bundle_id']}/pack"
    whole = device.get(path)
    assert (whole.status_code, whole.mimetype) == (200, "application/octet-stream")
    size = len(whole.data)

    rest = device.get(path, {"Range": "bytes=10-"})
    assert (rest.status_code, rest.data) == (206, whole.data[10:])
    assert rest.headers["Content-Range"] == f"bytes 10-{size - 1}/{size}"
    assert device.get(path, {"Range": "bytes=0-"}).data == whole.data
    for start in (size, size + 1):
        reply = device.get(path, {"Range": f"bytes={start}-"})
        assert (reply.status_code, reply.json["error"]) == (416, "bad_range")


def test_a_range_of_an_empty_pack_is_416(device, fake_renderer):
    path = f"/api/v1/bundles/{device.make_bundle()['bundle_id']}/pack"
    assert device.get(path).data == b""
    reply = device.get(path, {"Range": "bytes=0-"})
    assert (reply.status_code, reply.json["error"]) == (416, "bad_range")


@pytest.mark.parametrize("bundle_id", ["nope", "..", "%2e%2e", "1790000000000-0000000g", "1790000000000-00000000.tmp"])
def test_an_unknown_bundle_is_404(device, bundle_id):
    for path in ("", "/manifest", "/pack"):
        reply = device.get(f"/api/v1/bundles/{bundle_id}{path}")
        assert (reply.status_code, reply.json["error"]) == (404, "not_found")


# Settings


def test_the_first_start_makes_a_private_key_and_prints_it_once(tmp_path, capsys):
    config = load_config(tmp_path)
    path = tmp_path / "server_config.json"
    assert len(config.access_key) >= 32
    assert config.access_key in capsys.readouterr().out
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert (config.port, config.collection_dir, config.decks) == (3345, tmp_path / "db", [])
    assert config.ankiweb is None

    assert load_config(tmp_path) == config
    assert capsys.readouterr().out == ""
    assert [p.name for p in tmp_path.iterdir()] == ["server_config.json"]


def test_a_copied_example_gets_a_key_and_keeps_its_settings(tmp_path):
    path = tmp_path / "server_config.json"
    settings = json.loads((sync_server.BASE_DIR / "server_config.example.json").read_text())
    path.write_text(json.dumps({**settings, "decks": ["Spanish"], "port": 4000}))
    config = load_config(tmp_path)
    assert config.access_key and (config.decks, config.port) == (["Spanish"], 4000)
    assert json.loads(path.read_text())["access_key"] == config.access_key
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("text", ["{", "[]", '{"port": "x"}', '{"port": true}', '{"decks": "A"}', '{"access_key": 1}', '{"ankiweb": 1}',
                                  '{"ankiweb_endpoint": "ftp://x/"}', '{"ankiweb_endpoint": null}'])
def test_bad_settings_are_explained(tmp_path, text):
    (tmp_path / "server_config.json").write_text(text)
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_ankiweb_settings(tmp_path):
    def load(**settings):
        (tmp_path / "server_config.json").write_text(json.dumps({"access_key": "k", **settings}))
        return load_config(tmp_path).ankiweb

    assert load(ankiweb=False, ankiweb_endpoint="http://127.0.0.1:1/") is None
    assert load(ankiweb=True).endpoint == ""
    assert load(ankiweb=True, ankiweb_endpoint="http://127.0.0.1:1").endpoint == "http://127.0.0.1:1/"


def test_sync_server_has_an_app(tmp_path, monkeypatch):
    monkeypatch.setattr(sync_server, "BASE_DIR", tmp_path)
    try:
        assert sync_server.app.test_client().get("/api/v1/status").status_code == 401
        assert sync_server.app is sync_server.app
    finally:
        vars(sync_server).pop("app", None)
