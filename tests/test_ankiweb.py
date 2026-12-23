"""Sync, against Anki's own sync server on this computer. conftest.only_local_syncs fails any test that goes further."""

import base64
import hashlib
import http.server
import io
import json
import logging
import os
import re
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
from anki.collection import Collection  # has to come before the other anki modules
from anki._backend import RustBackend
from anki.sync_pb2 import FullUploadOrDownloadRequest, SyncAuth, SyncCollectionResponse
from conftest import KEY, Anki, Device, review
from PIL import Image

import server.ankiweb as ankiweb_module
from server import bundles as bundles_module
from server import collection as collection_module
from server import reviews as reviews_module
from server.ankiweb import BACKUPS, main
from server.app import create_app
from server.config import AnkiWebSettings

USERNAME, PASSWORD = "tester@example.com", "made-up-password"


def _quick_hash():
    # The sync server's own way to store a password is slow on purpose: 0.3 s for each start and each login.
    def encode(data):
        return base64.b64encode(data).decode().rstrip("=")

    salt = b"0123456789abcdef"
    return f"$pbkdf2-sha256$i=1000,l=32${encode(salt)}${encode(hashlib.pbkdf2_hmac('sha256', PASSWORD.encode(), salt, 1000))}"


_full_sync = RustBackend.full_upload_or_download  # the real one: tests need it to fill the sync server


class SyncServer:
    """python -m anki.syncserver, on a free port, with one account."""

    def __init__(self, folder):
        self._folder = folder
        self._process = None
        self.port = 0  # any free one
        self.start()

    def start(self):
        env = {
            **os.environ,
            "SYNC_USER1": f"{USERNAME}:{_quick_hash()}",
            "PASSWORDS_HASHED": "1",
            "SYNC_HOST": "127.0.0.1",
            "SYNC_PORT": str(self.port),
            "SYNC_BASE": str(self._folder),
            "RUST_LOG": "anki=info",
        }
        command = [sys.executable, "-W", "ignore", "-m", "anki.syncserver"]
        with (self._folder.parent / "syncserver.log").open("wb") as output:
            self._process = subprocess.Popen(command, env=env, stdout=output, stderr=output)
        for _ in range(400):
            found = re.search(r"127\.0\.0\.1:(\d+)", (self._folder.parent / "syncserver.log").read_text())
            if found:
                self.port = int(found[1])
                return
            assert self._process.poll() is None, "the sync server didn't start"
            time.sleep(0.05)
        raise AssertionError("the sync server never said it was listening")

    def stop(self):
        self._process.kill()
        self._process.wait()

    @property
    def endpoint(self):
        return f"http://127.0.0.1:{self.port}/"

    def auth(self, col):
        key = col.sync_login(USERNAME, PASSWORD, self.endpoint).hkey
        return SyncAuth(hkey=key, endpoint=self.endpoint)

    def replace_with(self, anki):
        """What Anki does when the user chooses "Upload to AnkiWeb"."""
        with anki.open() as col:
            auth = self.auth(col)
            col.close_for_full_sync()
            _full_sync(col._backend, FullUploadOrDownloadRequest(auth=auth, upload=True))
            col.reopen(after_full_sync=True)


class Copy(Anki):
    """Another copy of the collection, such as the phone's."""

    def __init__(self, folder, sync_server):
        super().__init__(folder)
        self._server = sync_server
        with self.open() as col:
            self._auth = sync_server.auth(col)
            col.close_for_full_sync()
            col.full_upload_or_download(auth=self._auth, server_usn=None, upload=False)
            col.reopen(after_full_sync=True)

    def sync(self):
        with self.open() as col:
            assert col.sync_collection(self._auth, False).required == SyncCollectionResponse.NO_CHANGES
            col.sync_media(self._auth)
            while col.media_sync_status().active:
                time.sleep(0.02)

    def review(self, card_id, rating=3):
        self.sync()
        self.answer(card_id, rating)
        self.sync()


@pytest.fixture
def sync_server(tmp_path):
    folder = tmp_path / "syncserver"
    folder.mkdir()
    running = SyncServer(folder)
    yield running
    running.stop()


@pytest.fixture
def config(config, tmp_path, sync_server):
    credentials = tmp_path / "anki_credentials.json"
    credentials.write_text(json.dumps({"username": USERNAME, "password": PASSWORD}))
    settings = AnkiWebSettings(credentials, tmp_path / "ankiweb_login.json", sync_server.endpoint)
    return replace(config, ankiweb=settings)


@pytest.fixture
def card(anki):
    return anki.add_review_card()


@pytest.fixture
def phone(tmp_path, anki, card, sync_server):
    """Everything in step: the server's collection, the sync server and the phone."""
    sync_server.replace_with(anki)
    return Copy(tmp_path / "phone", sync_server)


def contents(anki):
    """Everything a sync could change."""
    with anki.open() as col:
        tables = {name: col.db.all(f"select * from {name} order by id") for name in ("cards", "notes", "revlog")}
        return tables, col.db.first("select scm, ls, usn from col")


def on_server(tmp_path, sync_server):
    """What a new copy of the collection would get."""
    on_server.count = getattr(on_server, "count", 0) + 1
    tables, (schema, _synced, _usn) = contents(Copy(tmp_path / f"copy{on_server.count}", sync_server))
    return tables, schema  # the other two go up each time anyone downloads it


def post(device, *reviews):
    reply = device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": list(reviews)})
    return reply.status_code, reply.json.get("error")


def ankiweb_status(device):
    body = device.get("/api/v1/status").json
    return body["ankiweb"], body["message"]


def test_these_tests_cant_reach_ankiweb_or_replace_a_collection_on_a_server(device, config, only_local_syncs):
    real_ankiweb = replace(config, ankiweb=replace(config.ankiweb, endpoint=""))
    assert post(Device(create_app(real_ankiweb).test_client())) == (503, "sync_failed")
    assert only_local_syncs == ["sync_login would have gone to the real AnkiWeb"]
    only_local_syncs.clear()


# Reviews


def test_an_uploaded_review_reaches_the_phone_once(anki, device, phone, card, record_bundle):
    record_bundle([card])
    answer = review(card)
    assert device.upload(answer) == [("applied", None)]
    assert ankiweb_status(device) == ("ok", "")
    assert device.upload(answer) == [("duplicate", None)]  # as after a lost reply
    phone.sync()
    phone.sync()
    assert device.upload(answer) == [("duplicate", None)]
    assert phone.revlog(card) == anki.revlog(card) == [(answer["answered_at_ms"], 3)]
    assert phone.card(card).due == anki.card(card).due
    assert phone.card(card).reps == anki.card(card).reps == 1


def test_a_card_reviewed_on_the_phone_after_the_bundle_is_skipped(anki, device, phone, card, fake_renderer):
    other = anki.add_review_card(front="Other")
    bundle_id = device.make_bundle()["bundle_id"]
    phone.review(card, 1)
    answers = [review(card, 4, bundle_id), review(other, 3, bundle_id)]
    assert device.upload(*answers) == [("skipped", "reviewed_elsewhere"), ("applied", None)]
    assert [rating for _id, rating in anki.revlog(card)] == [1]
    phone.sync()
    for each in (card, other):
        assert phone.revlog(each) == anki.revlog(each)
        assert len(phone.revlog(each)) == 1


def test_a_bundle_has_what_changed_on_the_phone(anki, device, phone, card, fake_renderer):
    phone.review(card)
    added = phone.add_review_card(front="New on the phone")
    phone.sync()
    assert [c["card_id"] for c in device.make_bundle()["cards"]] == [str(added)]


def test_an_answer_in_the_millisecond_a_sync_ended_is_still_sent(device, phone, card, record_bundle, monkeypatch):
    # Anki finds "no changes" by comparing times, so it would miss this one.
    record_bundle([card])
    real = reviews_module._apply_once

    def apply_at_once(col, *args):
        result = real(col, *args)
        col.db.execute("update col set mod = ls")
        return result

    monkeypatch.setattr(reviews_module, "_apply_once", apply_at_once)
    assert device.upload(review(card)) == [("applied", None)]
    phone.sync()
    assert len(phone.revlog(card)) == 1


def test_everyday_use_never_leads_to_a_full_sync(anki, device, phone, card, fake_renderer):
    def schema():
        with anki.open() as col:
            return col.db.scalar("select scm from col")

    before = schema()
    for round_number in range(3):
        added = anki.add_review_card(front=str(round_number))
        assert ankiweb_status(device)[0] == "ok"
        bundle_id = device.make_bundle()["bundle_id"]
        assert device.upload(review(added, bundle_id=bundle_id)) == [("applied", None)]
        phone.sync()
        assert ankiweb_status(device) == ("ok", "")
    assert schema() == before


# When the sync server can't be reached


def test_with_the_sync_server_down_nothing_is_applied_and_a_later_upload_works(
    anki, device, phone, card, sync_server, record_bundle, ledger_rows
):
    record_bundle([card])
    answer = review(card)
    sync_server.stop()
    before = contents(anki)
    assert post(device, answer) == (503, "sync_failed")
    assert ledger_rows() == []
    assert contents(anki) == before
    state, message = ankiweb_status(device)
    assert state == "error" and "reach AnkiWeb" in message

    sync_server.start()
    assert device.upload(answer) == [("applied", None)]
    assert ankiweb_status(device) == ("ok", "")
    phone.sync()
    assert phone.revlog(card) == anki.revlog(card) and len(phone.revlog(card)) == 1


def test_if_only_the_second_sync_fails_the_reviews_count_and_go_next_time(
    anki, device, phone, card, sync_server, record_bundle, monkeypatch
):
    record_bundle([card])
    answer = review(card)
    real = reviews_module._apply_once

    def stop_then_apply(*args):
        sync_server.stop()
        return real(*args)

    monkeypatch.setattr(reviews_module, "_apply_once", stop_then_apply)
    assert device.upload(answer) == [("applied", None)]
    assert ankiweb_status(device)[0] == "error"
    # The device lost the reply and sends it again while the sync server is still down.
    assert post(device, answer) == (503, "sync_failed")

    monkeypatch.setattr(reviews_module, "_apply_once", real)
    sync_server.start()
    assert device.upload(answer) == [("duplicate", None)]
    assert ankiweb_status(device) == ("ok", "")
    phone.sync()
    assert phone.revlog(card) == anki.revlog(card) and len(phone.revlog(card)) == 1


def test_a_bundle_is_still_made_with_the_sync_server_down(device, phone, card, sync_server, fake_renderer):
    sync_server.stop()
    assert [c["card_id"] for c in device.make_bundle()["cards"]] == [str(card)]
    assert ankiweb_status(device)[0] == "error"


def test_a_sync_server_that_never_answers(device, phone, card, config, record_bundle, monkeypatch):
    record_bundle([card])
    device.upload()  # logs in
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), None) as silent:  # listens, but nothing handles requests
        saved = json.loads(config.ankiweb.login_path.read_text())
        saved["new_endpoint"] = f"http://127.0.0.1:{silent.server_port}/"
        config.ankiweb.login_path.write_text(json.dumps(saved))
        monkeypatch.setattr(ankiweb_module, "IO_TIMEOUT_S", 1)
        assert post(device, review(card)) == (503, "sync_failed")


def test_requests_dont_hang_while_the_collection_is_syncing(device, card, record_bundle, monkeypatch):
    record_bundle([card])
    monkeypatch.setattr(collection_module, "WAIT_S", 0.1)
    with collection_module._lock:
        assert device.get("/api/v1/status").json["error"] == "collection_busy"
        assert post(device, review(card)) == (503, "collection_busy")


# Full syncs


def _schema_changed_here(anki, _phone, _sync_server):
    with anki.open() as col:
        col.models.add_field(col.models.by_name("Basic"), col.models.new_field("Extra"))
        col.set_schema_modified()
        col.set_config("changed", 1)


def _schema_changed_on_ankiweb(_anki, phone, sync_server):
    _schema_changed_here(phone, None, None)
    sync_server.replace_with(phone)


def _no_cards_here(anki, _phone, _sync_server):
    for path in anki.folder.glob("collection.anki2*"):
        path.unlink()
    with anki.open():
        pass


def _no_cards_on_ankiweb(_anki, _phone, sync_server):
    sync_server.stop()
    for path in sync_server._folder.rglob("collection.anki2*"):
        path.unlink()
    sync_server.start()


@pytest.mark.parametrize(
    "change, advice",
    [
        (_schema_changed_here, "only you can choose"),
        (_schema_changed_on_ankiweb, "only you can choose"),
        (_no_cards_here, "first-download"),
        (_no_cards_on_ankiweb, "AnkiWeb has no cards"),
    ],
)
def test_when_a_full_sync_is_needed_neither_side_changes(
    anki, device, phone, card, sync_server, record_bundle, ledger_rows, fake_renderer, tmp_path, change, advice
):
    record_bundle([card])
    change(anki, phone, sync_server)
    here, there = contents(anki), on_server(tmp_path, sync_server)
    for _ in range(2):  # trying again mustn't wear it down
        reply = device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [review(card)]})
        assert (reply.status_code, reply.json["error"]) == (503, "needs_attention")
        assert advice in reply.json["message"]
        assert ankiweb_status(device) == ("needs_attention", reply.json["message"])
    device.make_bundle()  # still works, with what's here
    assert ankiweb_status(device)[0] == "needs_attention"
    assert contents(anki) == here
    assert on_server(tmp_path, sync_server) == there
    assert ledger_rows() == []


def test_uploads_work_again_once_the_user_has_settled_a_full_sync(
    anki, device, phone, card, sync_server, record_bundle
):
    record_bundle([card])
    answer = review(card)
    _schema_changed_here(anki, phone, sync_server)
    assert post(device, answer) == (503, "needs_attention")
    sync_server.replace_with(anki)
    assert device.upload(answer) == [("applied", None)]
    assert ankiweb_status(device) == ("ok", "")


def test_the_only_full_sync_in_the_code_is_a_download():
    root = Path(ankiweb_module.__file__).parent.parent
    code = "".join(path.read_text() for path in [root / "sync_server.py", *(root / "server").glob("*.py")])
    assert re.findall(r"full_upload_or_download.*", code) == [
        "full_upload_or_download(auth=auth, server_usn=None, upload=False)"
    ]
    assert "FullUploadOrDownloadRequest" not in code


# Logging in


def test_only_the_login_key_is_kept_and_only_the_user_can_read_it(device, phone, config):
    path = config.ankiweb.login_path
    device.upload()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    saved = json.loads(path.read_text())
    assert set(saved) == {"key", "endpoint", "new_endpoint"} and saved["key"]
    assert USERNAME not in path.read_text() and PASSWORD not in path.read_text()

    config.ankiweb.credentials_path.unlink()  # not needed again
    device.upload()
    assert ankiweb_status(device) == ("ok", "")
    assert json.loads(path.read_text()) == saved


@pytest.mark.parametrize("text", ['{"key": "refused", "endpoint": "ENDPOINT", "new_endpoint": ""}', "{", "[]", "{}"])
def test_a_refused_or_broken_login_key_is_replaced(device, phone, config, sync_server, text):
    path = config.ankiweb.login_path
    path.write_text(text.replace("ENDPOINT", sync_server.endpoint))
    device.upload()
    assert ankiweb_status(device) == ("ok", "")
    assert json.loads(path.read_text())["key"] not in ("", "refused")


def test_a_key_isnt_sent_to_another_sync_server(device, phone, config, monkeypatch):
    path = config.ankiweb.login_path
    path.write_text(json.dumps({"key": "elsewhere", "endpoint": "", "new_endpoint": "http://127.0.0.1:9/"}))
    sent = []
    real = RustBackend.sync_collection
    monkeypatch.setattr(
        RustBackend, "sync_collection", lambda self, **kw: sent.append(kw["auth"].hkey) or real(self, **kw)
    )
    device.upload()
    assert ankiweb_status(device) == ("ok", "")
    assert sent and "elsewhere" not in sent


@pytest.mark.parametrize(
    "text, advice",
    [
        (None, "needs anki_credentials.json"),
        ("{", "must be JSON"),
        ("[]", "must be JSON"),
        (json.dumps({"username": USERNAME}), "must be JSON"),
        (json.dumps({"username": USERNAME, "password": ""}), "must be JSON"),
        (json.dumps({"username": USERNAME, "password": "wrong"}), "refused the user name or password"),
    ],
)
def test_bad_credentials_are_explained(device, phone, card, config, record_bundle, text, advice):
    record_bundle([card])
    path = config.ankiweb.credentials_path
    path.unlink() if text is None else path.write_text(text)
    reply = device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [review(card)]})
    assert (reply.status_code, reply.json["error"]) == (503, "sync_failed")
    assert advice in reply.json["message"]


def test_a_move_to_another_address_is_remembered(device, phone, config, sync_server, tmp_path):
    """AnkiWeb spreads accounts over several servers, and its main address sends each account on to its own."""
    asked = []

    class Moved(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            asked.append(self.path)
            self.send_response(308)
            self.send_header("Location", sync_server.endpoint)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_args):
            pass

    device.upload()
    key = json.loads(config.ankiweb.login_path.read_text())["key"]
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Moved) as moved:
        threading.Thread(target=moved.serve_forever, daemon=True).start()
        endpoint = f"http://127.0.0.1:{moved.server_port}/"
        config = replace(config, ankiweb=replace(config.ankiweb, endpoint=endpoint))
        config.ankiweb.login_path.write_text(json.dumps({"key": key, "endpoint": endpoint, "new_endpoint": ""}))
        device = Device(create_app(config).test_client())
        for _ in range(2):
            device.upload()
            assert ankiweb_status(device) == ("ok", "")
        moved.shutdown()
    assert asked == ["/sync/meta"]
    saved = json.loads(config.ankiweb.login_path.read_text())
    assert (saved["key"], saved["new_endpoint"]) == (key, sync_server.endpoint)


def test_nothing_private_in_logs_or_replies(device, phone, card, config, sync_server, record_bundle, caplog):
    caplog.set_level(logging.DEBUG)
    record_bundle([card])
    replies = []

    def upload():
        reply = device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [review(card)]})
        replies.append(reply.get_data(as_text=True) + device.get("/api/v1/status").get_data(as_text=True))
        return reply.status_code

    good = config.ankiweb.credentials_path.read_text()
    config.ankiweb.credentials_path.write_text(good.replace(PASSWORD, "wrong-password"))
    assert upload() == 503
    config.ankiweb.credentials_path.write_text(good)
    assert upload() == 200
    key = json.loads(config.ankiweb.login_path.read_text())["key"]
    sync_server.stop()
    assert upload() == 503
    everything = caplog.text + "".join(replies)
    assert "sync" in caplog.text
    for private in (USERNAME, PASSWORD, "wrong-password", key):
        assert private not in everything


def test_private_things_are_taken_out_of_ankis_own_messages(config):
    ankiweb = ankiweb_module.AnkiWeb(config)
    ankiweb._credentials()
    ankiweb._auth("the-key", "")
    text = f"key the-key, password {PASSWORD}, account <{USERNAME}>\n or someone.else@example.org"
    assert ankiweb._clean(text) == "key <private>, password <private>, account <<private>> or <private>"


# Backups


def _backups(anki):
    return sorted(path.name for path in (anki.folder / BACKUPS).iterdir())


def test_one_backup_a_day_from_before_the_first_sync(anki, device, phone, card, record_bundle, tmp_path):
    record_bundle([card])
    phone.review(card)
    device.upload()
    device.upload()
    (name,) = _backups(anki)
    assert name.startswith(time.strftime("backup-%Y-%m-%d-"))
    assert len(anki.revlog(card)) == 1

    # The backup has the collection as it was before the phone's review came.
    restored = tmp_path / "restored"
    restored.mkdir()
    col = Collection(str(restored / "collection.anki2"))
    col.close_for_full_sync()
    col._backend.close_collection(downgrade_to_schema11=False)
    col._backend.import_collection_package(
        col_path=col.path,
        backup_path=str(anki.folder / BACKUPS / name),
        media_folder=str(restored / "collection.media"),
        media_db=str(restored / "collection.media.db2"),
    )
    col.reopen()
    try:
        assert col.db.list("select id from cards") == [card]
        assert col.db.scalar("select count() from revlog") == 0
    finally:
        col.close()


def test_the_last_14_backups_are_kept_and_nothing_else_is_touched(anki, device, phone):
    folder = anki.folder / BACKUPS
    folder.mkdir()
    old = [f"backup-2020-01-{day:02}-10.00.00.colpkg" for day in range(1, 21)]
    others = ["backup-2020-01-01.colpkg", "mine.colpkg", "notes.txt"]
    for name in old + others:
        (folder / name).write_text("x")
    device.upload()
    kept = [name for name in _backups(anki) if name not in others]
    assert len(kept) == 14
    assert kept[:13] == old[-13:]
    assert set(others) < set(_backups(anki))


def test_no_backup_means_no_sync(anki, device, phone, card, record_bundle, ledger_rows, fake_renderer):
    record_bundle([card])
    phone.review(card)
    (anki.folder / BACKUPS).write_text("in the way")
    assert post(device, review(card)) == (503, "sync_failed")
    device.make_bundle()
    assert "back up" in ankiweb_status(device)[1]
    assert ledger_rows() == [] and anki.revlog(card) == []


# Media files


def _media(anki):
    folder = anki.folder / "collection.media"
    folder.mkdir(exist_ok=True)
    return folder


def test_pictures_arrive_before_the_cards_are_drawn(anki, device, phone, fake_renderer, monkeypatch):
    (_media(phone) / "from phone.png").write_bytes(b"phone")
    (_media(anki) / "from server.png").write_bytes(b"server")
    phone.sync()
    seen = []
    real = fake_renderer.render

    def render(self, card):
        seen.extend(path.name for path in _media(anki).iterdir())
        return real(self, card)

    monkeypatch.setattr(fake_renderer, "render", render)
    device.make_bundle()
    assert "from phone.png" in seen
    phone.sync()
    assert (_media(phone) / "from server.png").read_bytes() == b"server"
    assert ankiweb_status(device) == ("ok", "")


def test_pictures_with_unusual_names_that_arrive_with_their_card_are_drawn(anki, device, phone, card, caplog):
    phone.review(card)  # so that only the new card is due
    # Not one with a "?": Anki doesn't sync those.
    names = ["a%20b.png", "50%25.png", "C#.png", "two words.png", "caf\u00e9.png"]
    for name in names:
        Image.new("RGB", (40, 40), (255, 0, 0)).save(_media(phone) / name, "PNG")
    added = phone.add_review_card(front="".join(f'<img src="{name}">' for name in names))
    phone.sync()
    assert not any((_media(anki) / name).exists() for name in names)

    manifest = device.make_bundle()

    assert [c["card_id"] for c in manifest["cards"]] == [str(added)]
    assert {name for name in names if not (_media(anki) / name).exists()} == set()
    assert [r.getMessage() for r in caplog.records if "media file" in r.getMessage()] == []
    pack = device.get(f"/api/v1/bundles/{manifest['bundle_id']}/pack").data
    start, length = manifest["cards"][0]["front"][0]
    page = Image.open(io.BytesIO(pack[start : start + length])).convert("RGB")
    red = sum(r > 200 and g < 60 and b < 60 for r, g, b in page.getdata())
    # Compression blurs the edges a little. One picture missing would be 1600 fewer.
    assert abs(red - len(names) * 40 * 40) < 800


def test_slow_media_holds_up_neither_requests_nor_the_bundle_for_long(
    device, phone, card, fake_renderer, record_bundle, monkeypatch
):
    record_bundle([card])
    gate, started = threading.Event(), threading.Event()

    def slow(_self):
        started.set()
        gate.wait(20)

    monkeypatch.setattr(ankiweb_module.AnkiWeb, "_run_media", slow)
    monkeypatch.setattr(bundles_module, "MEDIA_WAIT_S", 1)
    monkeypatch.setattr(collection_module, "WAIT_S", 0.3)
    bundle_id = device.post("/api/v1/bundles", {"limit": 10}).json["bundle_id"]
    assert started.wait(20)
    assert device.upload(review(card)) == [("applied", None)]
    assert ankiweb_status(device)[0] == "ok"
    assert device.get(f"/api/v1/bundles/{bundle_id}").json["status"] == "building"
    assert device.wait_for_bundle(bundle_id)["status"] == "ready"
    gate.set()


def test_an_emptied_media_folder_doesnt_delete_everyones_pictures(anki, device, phone, fake_renderer):
    picture = _media(anki) / "a.png"
    picture.write_bytes(b"x")
    device.make_bundle()
    phone.sync()
    assert (_media(phone) / "a.png").exists()

    picture.unlink()
    device.make_bundle()
    assert "collection.media folder is empty" in ankiweb_status(device)[1]
    phone.sync()
    assert (_media(phone) / "a.png").exists()

    picture.write_bytes(b"x")
    device.make_bundle()
    assert ankiweb_status(device) == ("ok", "")


# The commands


@pytest.fixture
def command(tmp_path, config, capsys):
    """command("sync") runs it with collection_dir set to tmp_path/collection, and returns (exit code, output)."""

    def run(*arguments, **changes):
        settings = {
            "access_key": KEY,
            "collection_dir": "collection",
            "ankiweb": True,
            "ankiweb_endpoint": config.ankiweb.endpoint,
            **changes,
        }
        (tmp_path / "server_config.json").write_text(json.dumps(settings))
        capsys.readouterr()
        code = main(list(arguments), tmp_path)
        output = capsys.readouterr()
        return code, (output.out + output.err).strip()

    return run


def test_status_and_sync_commands(anki, phone, card, command, tmp_path, sync_server):
    assert command("sync") == (0, "Synced.")
    assert command("status") == (0, "Everything is in sync.")
    (_media(phone) / "a.png").write_bytes(b"x")
    phone.review(card)
    assert command("sync") == (0, "Synced.")
    assert anki.revlog(card) == phone.revlog(card)
    assert (_media(anki) / "a.png").exists()

    anki.answer(card, 3)
    before = on_server(tmp_path, sync_server)
    code, output = command("status")
    assert code == 0 and "changes to sync" in output
    assert on_server(tmp_path, sync_server) == before

    _schema_changed_here(anki, phone, sync_server)
    here = contents(anki)
    for name in ("status", "sync"):
        code, output = command(name)
        assert code == 1 and "only you can choose" in output
    assert (contents(anki), on_server(tmp_path, sync_server)) == (here, before)


def test_commands_do_nothing_when_sync_is_off_or_the_command_is_unknown(anki, phone, command):
    for name in ("status", "sync", "first-download"):
        code, output = command(name, ankiweb=False)
        assert code == 1 and "sync is off" in output
    for arguments in ((), ("upload",), ("first-download", "--force")):
        assert command(*arguments)[0] == 2
    assert not (anki.folder / BACKUPS).exists()


def _delete_collection(anki):
    for path in anki.folder.glob("collection.anki2*"):
        path.unlink()


@pytest.mark.parametrize("existing", ["no folder", "no collection", "an empty collection"])
def test_first_download(anki, phone, card, command, existing):
    (_media(phone) / "a.png").write_bytes(b"x")
    phone.sync()
    _delete_collection(anki)
    if existing == "no folder":
        anki.folder.rename(anki.folder.with_name("old"))
    elif existing == "an empty collection":
        with anki.open():
            pass
    assert command("first-download") == (0, "Downloaded 1 cards.")
    assert anki.card(card).id == card
    assert (_media(anki) / "a.png").read_bytes() == b"x"
    assert command("status") == (0, "Everything is in sync.")


def test_first_download_refuses_when_there_are_cards(anki, phone, card, command, sync_server, tmp_path):
    phone.review(card)
    here, there = contents(anki), on_server(tmp_path, sync_server)
    code, output = command("first-download")
    assert code == 1 and "already has cards" in output
    assert (contents(anki), on_server(tmp_path, sync_server)) == (here, there)


def test_first_download_after_deleting_every_card_doesnt_delete_them_on_ankiweb(
    anki, phone, card, command, sync_server, tmp_path
):
    with anki.open() as col:
        col.remove_notes(col.db.list("select id from notes"))
    there = on_server(tmp_path, sync_server)
    assert command("first-download") == (0, "Downloaded 1 cards.")
    assert on_server(tmp_path, sync_server) == there
    phone.sync()
    assert phone.card(card).id == card


def test_first_download_with_nothing_to_download(anki, sync_server, command):
    _delete_collection(anki)
    code, output = command("first-download")
    assert code == 1 and "nothing to download" in output
    assert not (anki.folder / "collection.anki2").exists()


def test_a_first_download_that_breaks_can_be_tried_again(anki, phone, card, command, monkeypatch):
    _delete_collection(anki)
    real = Collection.full_upload_or_download

    def lose_the_key(self, *, auth, server_usn, upload):
        real(self, auth=SyncAuth(hkey="refused", endpoint=auth.endpoint), server_usn=server_usn, upload=upload)

    monkeypatch.setattr(Collection, "full_upload_or_download", lose_the_key)
    assert command("first-download")[0] == 1
    monkeypatch.setattr(Collection, "full_upload_or_download", real)
    assert command("first-download") == (0, "Downloaded 1 cards.")


def _not_a_database(path):
    path.write_bytes(b"not a database " * 500)


def _cut_short(path):
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])


def _from_a_newer_anki(path):
    db = sqlite3.connect(str(path))
    db.execute("update col set ver = 99")
    db.commit()
    db.close()


@pytest.mark.parametrize("name", ["status", "sync", "first-download"])
@pytest.mark.parametrize("damage", [_not_a_database, _cut_short, _from_a_newer_anki])
def test_commands_fail_plainly_and_change_nothing_if_the_collection_cant_be_opened(
    anki, phone, card, command, sync_server, tmp_path, caplog, name, damage
):
    path = anki.folder / "collection.anki2"
    damage(path)
    before, there = path.read_bytes(), on_server(tmp_path, sync_server)
    code, output = command(name)
    assert code == 1
    assert output.startswith("The server can't use its Anki collection.") and "\n" not in output
    assert path.read_bytes() == before
    assert on_server(tmp_path, sync_server) == there
    assert not (anki.folder / BACKUPS).exists()
    for private in (USERNAME, PASSWORD, str(tmp_path)):
        assert private not in output + caplog.text


class PanicException(BaseException):
    """Like the one from Anki's Rust code."""


@pytest.mark.parametrize("name", ["status", "sync", "first-download"])
@pytest.mark.parametrize("error", [RuntimeError, PanicException])
def test_commands_fail_plainly_whatever_goes_wrong(anki, phone, command, caplog, monkeypatch, name, error):
    def broken(_ankiweb):
        raise error(f"no luck for {USERNAME}")

    monkeypatch.setitem(ankiweb_module.COMMANDS, name, broken)
    code, output = command(name)
    assert code == 1
    assert output.startswith("Something went wrong") and "\n" not in output
    assert "no luck for <private>" in caplog.text and USERNAME not in caplog.text


def test_commands_fail_if_only_the_media_files_didnt_sync(anki, phone, card, command, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("no luck")

    monkeypatch.setattr(RustBackend, "sync_media", broken)
    code, output = command("sync")
    assert code == 1 and "pictures and sounds aren't" in output and "Synced." not in output
    _delete_collection(anki)
    code, output = command("first-download")
    assert code == 1 and "pictures and sounds aren't" in output and "Downloaded" not in output
    assert anki.card(card).id == card


def test_commands_fail_plainly_if_the_settings_cant_be_read(tmp_path, capsys):
    (tmp_path / "server_config.json").mkdir()
    for name in ("status", "sync", "first-download"):
        assert main([name], tmp_path) == 1
        output = capsys.readouterr()
        assert output.err == "Can't read or save server_config.json: Is a directory.\n" and not output.out
