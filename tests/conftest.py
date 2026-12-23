"""Everything here uses throwaway collections in temporary folders."""

import os
import shutil
import time
import uuid

# If a test ever tried to sync with the real AnkiWeb, this stops it leaving the computer: nothing listens there. It has
# to be set before Anki makes its first connection, and the processes that tests start get it too.
os.environ.update({name: "http://127.0.0.1:9" for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")})
os.environ.update({name: "127.0.0.1,localhost" for name in ("NO_PROXY", "no_proxy")})

import pytest
from anki.collection import Collection
from anki._backend import RustBackend
from anki.consts import CARD_TYPE_REV, QUEUE_TYPE_REV

from server import bundles as bundles_module
from server.app import create_app
from server.config import Config
from server.ledger import Ledger
from server.render import CardPages

KEY = "test-key"
DAY_MS = 86400 * 1000


def now_ms():
    return int(time.time() * 1000)


class Anki:
    """A throwaway collection, and what a person with Anki open could do to it."""

    def __init__(self, folder):
        self.folder = folder
        folder.mkdir()
        with self.open() as col:
            # 100 days old, so that due dates in the past are possible.
            col.db.execute("update col set crt = crt - 86400 * 100")

    def open(self):
        return _Opened(str(self.folder / "collection.anki2"))

    def copy(self, folder):
        """The same collection again, in another folder."""
        shutil.copytree(self.folder, folder)
        twin = object.__new__(Anki)
        twin.folder = folder
        return twin

    def add_review_card(self, deck="Default", front="Question", ivl=10):
        with self.open() as col:
            card = _add(col, deck, front)
            card.type, card.queue = CARD_TYPE_REV, QUEUE_TYPE_REV
            card.due, card.ivl, card.factor = col.sched.today, ivl, 2500
            col.update_card(card)
            return card.id

    def add_new_card(self, deck="Default", front="Question"):
        with self.open() as col:
            return _add(col, deck, front).id

    def add_occlusion(self, image, occlusions, header="", extra="", css="", script=None, back=None):
        """A note of Anki's own image occlusion type: {cloze number: card ID}. `script` and `back` replace its template's."""
        name = f"occlusion {uuid.uuid4().hex}.png"
        with self.open() as col:
            image.save(self.folder / name)
            col.add_image_occlusion_notetype()
            kind = col.models.by_name("Image Occlusion")
            if css or back or script is not None:
                kind = col.models.copy(kind)
                kind["css"] += css
                if script is not None:
                    template = kind["tmpls"][0]
                    for side in ("qfmt", "afmt"):
                        start, end = template[side].index("<script>"), template[side].index("</script>")
                        template[side] = f"{template[side][:start]}<script>{script}{template[side][end:]}"
                if back:
                    kind["tmpls"][0]["afmt"] = back
                col.models.update_dict(kind)
            col.add_image_occlusion_note(
                notetype_id=kind["id"],
                image_path=str(self.folder / name),
                occlusions=occlusions,
                header=header,
                back_extra=extra,
                tags=[],
            )
            note_id = col.db.scalar("select max(id) from notes")
            return {col.get_card(card).ord + 1: card for card in col.card_ids_of_note(note_id)}

    def answer(self, card_id, rating):
        with self.open() as col:
            card = col.get_card(card_id)
            card.start_timer()
            col.sched.answerCard(card, rating)

    def card(self, card_id):
        with self.open() as col:
            return col.get_card(card_id)

    def today(self):
        with self.open() as col:
            return col.sched.today

    def revlog(self, card_id):
        """[(id, rating)], oldest first."""
        with self.open() as col:
            rows = col.db.all("select id, ease from revlog where cid = ? order by id", card_id)
            return [tuple(row) for row in rows]


class _Opened:
    def __init__(self, path):
        self._path = path

    def __enter__(self):
        self._col = Collection(self._path)
        return self._col

    def __exit__(self, *_exc):
        self._col.close()


def _add(col, deck, front):
    note = col.new_note(col.models.by_name("Basic"))
    note["Front"], note["Back"] = front, "Answer"
    col.add_note(note, col.decks.id(deck))
    return note.cards()[0]


class Device:
    """Talks to the server over HTTP, as the handheld does."""

    def __init__(self, client):
        self._client = client
        self._headers = {"Authorization": f"Bearer {KEY}"}

    def get(self, path, headers=None):
        return self._client.get(path, headers={**self._headers, **(headers or {})})

    def post(self, path, body):
        return self._client.post(path, headers=self._headers, json=body)

    def upload(self, *reviews):
        """[(status, reason)] for each review."""
        reply = self.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": list(reviews)})
        assert reply.status_code == 200, reply.json
        assert [r["review_id"] for r in reply.json["results"]] == [r["review_id"] for r in reviews]
        return [(r["status"], r["reason"]) for r in reply.json["results"]]

    def wait_for_bundle(self, bundle_id):
        for _ in range(1200):
            state = self.get(f"/api/v1/bundles/{bundle_id}").json
            if state["status"] != "building":
                return state
            time.sleep(0.05)
        raise AssertionError("the bundle never finished")

    def make_bundle(self, limit=200):
        """The manifest of a finished bundle."""
        reply = self.post("/api/v1/bundles", {"limit": limit})
        assert reply.status_code == 202, reply.json
        state = self.wait_for_bundle(reply.json["bundle_id"])
        assert state["status"] == "ready", state
        return self.get(f"/api/v1/bundles/{reply.json['bundle_id']}/manifest").json


def review(card_id, rating=3, bundle_id="b1", answered_at_ms=None, **changes):
    fields = {
        "review_id": uuid.uuid4().hex,
        "bundle_id": bundle_id,
        "card_id": str(card_id),
        "rating": rating,
        "answered_at_ms": now_ms() if answered_at_ms is None else answered_at_ms,
        "time_exact": True,
        "time_taken_ms": 4200,
    }
    return {**fields, **changes}


@pytest.fixture(autouse=True)
def only_local_syncs(monkeypatch):
    """Fails any test that syncs with anything but a server on this computer, or that replaces what's on a server.

    The code under test turns errors into replies, so raising isn't enough: the test is also failed at the end.
    """
    wrong = []

    def guard(name, endpoint_of):
        real = getattr(RustBackend, name)

        def checked(self, *args, **kwargs):
            endpoint = endpoint_of(*args, **kwargs)
            if not endpoint.startswith("http://127.0.0.1:"):
                wrong.append(f"{name} would have gone to {endpoint or 'the real AnkiWeb'}")
                raise AssertionError(wrong[-1])
            if name == "full_upload_or_download" and args[0].upload:
                wrong.append("a full upload")
                raise AssertionError(wrong[-1])
            return real(self, *args, **kwargs)

        monkeypatch.setattr(RustBackend, name, checked)

    guard("sync_login", lambda request: request.endpoint)
    guard("sync_status", lambda auth: auth.endpoint)
    guard("sync_media", lambda auth: auth.endpoint)
    guard("sync_collection", lambda auth, sync_media: auth.endpoint)
    guard("full_upload_or_download", lambda request: request.auth.endpoint)
    yield wrong
    assert not wrong


@pytest.fixture
def anki(tmp_path):
    return Anki(tmp_path / "collection")


@pytest.fixture
def config(tmp_path, anki):
    return Config(access_key=KEY, collection_dir=anki.folder, cache_dir=tmp_path / "cache")


@pytest.fixture
def device(config):
    return Device(create_app(config).test_client())


@pytest.fixture
def record_bundle(anki):
    """Puts a bundle in the ledger without rendering it: record_bundle([card_id], days_ago=4)."""

    def record(card_ids, bundle_id="b1", days_ago=1):
        with anki.open() as col, Ledger(anki.folder) as ledger:
            last = {c: col.db.scalar("select max(id) from revlog where cid = ?", c) or 0 for c in card_ids}
            ledger.add_bundle(bundle_id, now_ms() - days_ago * DAY_MS, last)
        return bundle_id

    return record


@pytest.fixture
def ledger_rows(anki):
    def rows():
        with Ledger(anki.folder) as ledger:
            return [dict(row) for row in ledger._db.execute("select * from reviews order by rowid")]

    return rows


class FakeRenderer:
    """Stands in for the browser, for tests that aren't about pictures."""

    alive = True
    gate = None  # an Event that holds rendering up until it's set

    def __init__(self, media_dir):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        pass

    def render(self, card):
        if self.gate:
            assert self.gate.wait(20)
        if "explode" in card.front:
            raise RuntimeError("can't draw this")
        front, back = f"front {card.card_id}".encode(), f"back {card.card_id}".encode()
        return CardPages([front], [back, back], 0)


@pytest.fixture
def fake_renderer(monkeypatch):
    monkeypatch.setattr(bundles_module, "Renderer", FakeRenderer)
    monkeypatch.setattr(FakeRenderer, "gate", None)
    return FakeRenderer
