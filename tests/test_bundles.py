import hashlib
import html
import io
import threading
import time

from anki.consts import CARD_TYPE_LRN
from conftest import now_ms, review
from PIL import Image

from server import bundles as bundles_module
from server import render
from server.app import create_app
from server.queue import choose_cards


def card_ids(manifest):
    return [int(card["card_id"]) for card in manifest["cards"]]


# Real pictures


def _pages(device, manifest, card, side):
    pack = device.get(f"/api/v1/bundles/{manifest['bundle_id']}/pack").data
    return [Image.open(io.BytesIO(pack[start : start + length])) for start, length in card[side]]


def _has_color(image, color):
    pixels = image.convert("RGB").getdata()
    return sum(all(abs(a - b) < 40 for a, b in zip(pixel, color)) for pixel in pixels) > 500


def test_a_real_bundle_from_request_to_upload(anki, device, caplog):
    (anki.folder / "collection.media").mkdir(exist_ok=True)
    Image.new("RGB", (100, 100), (255, 0, 0)).save(anki.folder / "collection.media" / "red square.png")
    picture = anki.add_review_card(front='<img src="red square.png">')
    long = anki.add_review_card(front="line<br>" * 30)
    missing = anki.add_review_card(front='Still shown <img src="nowhere.png">')
    red = Image.new("RGB", (100, 100), (255, 0, 0))
    good = "{{c1::image-occlusion:rect:left=0:top=0:width=1:height=1}}"
    covered = anki.add_occlusion(red, good)[1]
    anki.add_occlusion(red, good.replace(":width=1", ""))  # its mask can't be drawn, so it's left out

    manifest = device.make_bundle()

    assert manifest["version"] == 1 and abs(manifest["created_at_ms"] - now_ms()) < 60_000
    assert sorted(card_ids(manifest)) == sorted([picture, long, missing, covered])
    by_id = {int(card["card_id"]): card for card in manifest["cards"]}
    assert _has_color(_pages(device, manifest, by_id[picture], "front")[0], (255, 0, 0))
    assert [_red_pixels(_pages(device, manifest, by_id[covered], side)[0]) > 500 for side in ("front", "back")] == [
        False,
        True,
    ]
    assert "one of its occlusion shapes is damaged" in caplog.text
    assert len(by_id[long]["front"]) > 1
    for card in manifest["cards"]:
        assert card["back_start"] == (len(card["front"]) - 1 if card is by_id[long] else 0)
        for side in ("front", "back"):
            for page in _pages(device, manifest, card, side):
                assert (page.format, page.size) == ("JPEG", (320, 240))
                assert "progressive" not in page.info

    pack = device.get(f"/api/v1/bundles/{manifest['bundle_id']}/pack").data
    assert (len(pack), hashlib.sha256(pack).hexdigest()) == (manifest["pack_size"], manifest["pack_sha256"])
    assert device.upload(review(picture, bundle_id=manifest["bundle_id"])) == [("applied", None)]


def test_a_card_can_only_load_files_inside_the_media_folder(anki, tmp_path):
    media = anki.folder / "collection.media"
    media.mkdir(exist_ok=True)
    (media / "ok.png").write_bytes(b"")
    (tmp_path / "secret").write_bytes(b"")
    (media / "link").symlink_to(tmp_path / "secret")
    renderer = render.Renderer(media)
    assert renderer._media_file("/ok.png") == (media / "ok.png").resolve()
    for path in ("/../secret", "/../../secret", f"/{tmp_path}/secret", "/link", "/", "/..", "/a\0b", "/nowhere"):
        assert renderer._media_file(path) is None


def _red_picture(path, size=100):
    path.parent.mkdir(exist_ok=True)
    Image.new("RGB", (size, size), (255, 0, 0)).save(path, "PNG")


def _red_pixels(image):
    return sum(r > 200 and g < 60 and b < 60 for r, g, b in image.convert("RGB").getdata())


def test_pictures_load_whatever_their_name(anki, device, caplog):
    names = [
        "two words.png",
        "C# chord.png",
        "50% off.png",
        "50%25 off.png",
        "100%.png",
        "a%20b.png",
        "why?.png",
        "what? 1#2%3.png",
        "caf\u00e9 \u65e5\u672c.png",
        "this & that.png",
        "it's.png",
        "a+b=c;d:e.png",
    ]
    for name in names:
        _red_picture(anki.folder / "collection.media" / name, 30)
    tags = [f'<img src="{html.escape(name)}">' for name in names]
    # Without quotes, with the name escaped already, and with a query.
    tags += ["<img src=100%.png>", '<img src="C%23%20chord.png">', '<img src="two words.png?v=2">']
    # All in one card, because each card takes the browser a second.
    anki.add_review_card(front="".join(tags))

    manifest = device.make_bundle()

    assert [r.getMessage() for r in caplog.records if "media file" in r.getMessage()] == []
    page = _pages(device, manifest, manifest["cards"][0], "front")[0]
    # Compression blurs the edges a little. One picture missing would be 900 fewer.
    assert abs(_red_pixels(page) - len(tags) * 30 * 30) < 600


def test_web_addresses_in_cards_are_left_alone(anki):
    addresses = [
        "https://example.com/a%20b%23.png?x=50%25&amp;y=1#part",
        "HTTP://example.com/a b.png",
        "//example.com/a%20b.png?x=1",
        "data:image/png;base64," + "AA+/" * 500 + "AA==",
    ]
    front = "".join(f'<img src="{address}">' for address in addresses)
    card = anki.add_review_card(front=front)
    with anki.open() as col:
        shown = render.read_card(col, card)
    renderer = render.Renderer(anki.folder / "collection.media")
    for side in (shown.front, shown.back):
        assert front in renderer._escape_media_names(side)


def test_escaped_names_cant_reach_outside_the_media_folder(anki, device):
    outside = anki.folder / "secret#.png"
    _red_picture(outside)
    _red_picture(anki.folder / "collection.media" / "ok.png")
    names = ["../secret#.png", "..%2Fsecret%23.png", "%2e%2e%2fsecret%23.png", "x/../../secret#.png", str(outside)]
    anki.add_review_card(front="".join(f'<img src="{name}">' for name in names))

    manifest = device.make_bundle()

    assert _red_pixels(_pages(device, manifest, manifest["cards"][0], "front")[0]) == 0


# Which cards


def test_new_cards_are_included_and_daily_limits_hold(anki, device, fake_renderer):
    for i in range(6):
        anki.add_review_card("A", f"r{i}")
        anki.add_review_card("A::Sub", f"s{i}")
        anki.add_new_card("B", f"n{i}")
    with anki.open() as col:
        for name, new, reviews in (("A", 0, 8), ("B", 4, 100)):
            conf = col.decks.add_config(name)
            conf["new"]["perDay"], conf["rev"]["perDay"] = new, reviews
            col.decks.update_config(conf)
            deck = col.decks.by_name(name)
            deck["conf"] = conf["id"]
            col.decks.save(deck)
        selected = col.decks.id("B")
        col.decks.set_current(selected)

    assert device.get("/api/v1/status").json["due"] == 12
    manifest = device.make_bundle()

    with anki.open() as col:
        kinds = [col.get_card(card).type for card in card_ids(manifest)]
        assert col.decks.get_current_id() == selected
    assert (kinds.count(2), kinds.count(0)) == (8, 4)
    # What was studied counts against today's limit.
    device.upload(*[review(card, 4, manifest["bundle_id"]) for card in card_ids(manifest)])
    assert device.make_bundle()["cards"] == []
    assert device.get("/api/v1/status").json["due"] == 0


def test_limit_and_deck_setting(anki, config):
    a = anki.add_review_card("A")
    sub = anki.add_review_card("A::Sub")
    anki.add_review_card("B")
    with anki.open() as col:
        assert {c.card_id for c in choose_cards(col, ["A", "A::Sub", "No such deck"], 200)} == {a, sub}
    with anki.open() as col:
        assert [c.card_id for c in choose_cards(col, ["A::Sub"], 200)] == [sub]
    with anki.open() as col:
        assert len(choose_cards(col, [], 200)) == 3
    with anki.open() as col:
        assert len(choose_cards(col, [], 2)) == 2


def test_steps_come_from_the_decks_settings(anki):
    new, learning, passed, failed = (
        anki.add_new_card(front="n"),
        anki.add_new_card(front="l"),
        anki.add_review_card(front="p"),
        anki.add_review_card(front="f"),
    )
    with anki.open() as col:
        conf = col.decks.config_dict_for_deck_id(1)
        conf["new"]["delays"], conf["lapse"]["delays"] = [1, 5, 10], [5, 10]
        col.decks.update_config(conf)
    anki.answer(learning, 3)
    anki.answer(failed, 1)
    anki.answer(failed, 3)

    def steps():
        with anki.open() as col:
            return {c.card_id: (c.steps_left, c.fail_steps) for c in choose_cards(col, [], 200)}

    assert steps() == {new: (3, 3), learning: (2, 3), passed: (1, 2), failed: (1, 2)}
    with anki.open() as col:
        assert col.get_card(learning).type == CARD_TYPE_LRN
        conf = col.decks.config_dict_for_deck_id(1)
        conf["new"]["delays"], conf["lapse"]["delays"] = [], []
        col.decks.update_config(conf)
    assert steps()[new] == (1, 1) and steps()[passed] == (1, 1)


def test_a_new_card_in_a_cramming_deck_takes_one_pass(anki):
    # A second pass would be a real review: the first sends the card back to its own deck.
    card = anki.add_new_card()
    with anki.open() as col:
        deck = col.sched.get_or_create_filtered_deck(0)
        deck.config.reschedule = False
        deck.config.search_terms[0].search = f"cid:{card}"
        col.sched.add_or_update_filtered_deck(deck)
    with anki.open() as col:
        (chosen,) = choose_cards(col, [], 200)
    assert (chosen.card_id, chosen.steps_left, chosen.fail_steps) == (card, 1, 1)


# Errors never become pictures


def _break_template(anki):
    """A note type whose template Anki can't render, as an old or damaged collection can have."""
    import sqlite3

    with anki.open() as col:
        model = col.models.copy(col.models.by_name("Basic"), add=False)
        model["name"], model["id"] = "Broken", 0
        col.models.add_dict(model)
        note = col.new_note(col.models.by_name("Broken"))
        note["Front"] = "x"
        col.add_note(note, 1)
        card, model_id = note.cards()[0].id, note.mid
    db = sqlite3.connect(anki.folder / "collection.anki2")
    (config,) = db.execute("select config from templates where ntid = ?", (model_id,)).fetchone()
    db.execute("update templates set config = ? where ntid = ?", (config.replace(b"{{Front}}", b"{{Wrong}}"), model_id))
    db.commit()
    db.close()
    return card


def test_a_card_anki_cant_render_is_left_out(anki, device, fake_renderer):
    broken = _break_template(anki)
    with anki.open() as col:
        assert "Wrong" in col.get_card(broken).question()  # Anki returns the error as if it were the card
    fine = anki.add_review_card()
    blank = anki.add_review_card(front="soon blank")
    with anki.open() as col:
        note = col.get_card(blank).note()
        note["Front"] = ""
        col.update_note(note)
    assert card_ids(device.make_bundle()) == [fine]


def test_a_card_the_browser_cant_draw_is_left_out(anki, device, fake_renderer):
    anki.add_review_card(front="explode")
    fine = anki.add_review_card(front="fine")
    manifest = device.make_bundle()
    assert card_ids(manifest) == [fine]
    assert device.get(f"/api/v1/bundles/{manifest['bundle_id']}").json == {
        "status": "ready", "done": 1, "total": 1, "error": None,
    }  # fmt: skip


def _fail(device):
    bundle_id = device.post("/api/v1/bundles", {"limit": 10}).json["bundle_id"]
    state = device.wait_for_bundle(bundle_id)
    assert state["status"] == "failed"
    reply = device.get(f"/api/v1/bundles/{bundle_id}/manifest")
    assert (reply.status_code, reply.json["error"]) == (409, "not_ready")
    return state["error"]


def test_a_bundle_with_no_drawable_cards_fails(anki, device, config, fake_renderer):
    anki.add_review_card(front="explode")
    assert _fail(device) == "internal_error"
    assert list(config.cache_dir.iterdir()) == []


def test_a_dead_browser_fails_the_bundle(anki, device, fake_renderer, monkeypatch):
    anki.add_review_card(front="fine")
    anki.add_review_card(front="explode")
    monkeypatch.setattr(fake_renderer, "alive", False)
    assert _fail(device) == "internal_error"


def test_anki_opening_while_a_bundle_is_made(anki, device, fake_renderer, monkeypatch):
    """The collection is only needed at the start. Taken before that, the bundle fails; after, it's fine."""
    card = anki.add_review_card()
    gate = threading.Event()
    monkeypatch.setattr(fake_renderer, "gate", gate)
    bundle_id = device.post("/api/v1/bundles", {"limit": 10}).json["bundle_id"]
    while device.get(f"/api/v1/bundles/{bundle_id}").json["total"] == 0:
        time.sleep(0.01)
    with anki.open():
        gate.set()
        assert device.wait_for_bundle(bundle_id)["status"] == "ready"
    assert card_ids(device.get(f"/api/v1/bundles/{bundle_id}/manifest").json) == [card]

    real = bundles_module.Bundles._read_cards

    def open_anki_first(self, job, limit):
        with anki.open():
            return real(self, job, limit)

    monkeypatch.setattr(bundles_module.Bundles, "_read_cards", open_anki_first)
    assert _fail(device) == "collection_busy"


# Several bundles


def test_two_requests_at_once_get_the_same_bundle(anki, device, fake_renderer, monkeypatch):
    anki.add_review_card()
    gate = threading.Event()
    monkeypatch.setattr(fake_renderer, "gate", gate)
    replies = []

    def ask():
        replies.append(device.post("/api/v1/bundles", {"limit": 10}))

    threads = [threading.Thread(target=ask) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert [reply.status_code for reply in replies] == [202] * 5
    (bundle_id,) = {reply.json["bundle_id"] for reply in replies}
    state = device.get(f"/api/v1/bundles/{bundle_id}").json
    assert (state["status"], state["error"]) == ("building", None)
    for name in ("manifest", "pack"):
        assert device.get(f"/api/v1/bundles/{bundle_id}/{name}").status_code == 409
    gate.set()
    assert device.wait_for_bundle(bundle_id) == {"status": "ready", "done": 1, "total": 1, "error": None}
    assert device.make_bundle()["bundle_id"] != bundle_id


def test_the_last_3_bundles_stay_and_older_cards_are_still_known(anki, device, config, fake_renderer):
    card = anki.add_review_card()
    ids = [device.make_bundle()["bundle_id"] for _ in range(5)]
    assert sorted(p.name for p in config.cache_dir.iterdir()) == sorted(ids[2:])
    for path in ("", "/manifest", "/pack"):
        reply = device.get(f"/api/v1/bundles/{ids[0]}{path}")
        assert (reply.status_code, reply.json["error"]) == (404, "not_found")
    assert device.upload(review(card, bundle_id=ids[0])) == [("applied", None)]


def test_bundles_survive_a_restart_but_half_made_ones_dont(anki, device, config, fake_renderer):
    anki.add_review_card()
    manifest = device.make_bundle()
    half_made = config.cache_dir / "1790000000000-00000000.tmp"
    half_made.mkdir()
    restarted = type(device)(create_app(config).test_client())
    path = f"/api/v1/bundles/{manifest['bundle_id']}"
    assert restarted.get(path).json["status"] == "ready"
    assert restarted.get(f"{path}/manifest").json == manifest
    assert not half_made.exists()


def test_a_bundle_with_nothing_due(device):
    manifest = device.make_bundle()
    assert (manifest["cards"], manifest["pack_size"]) == ([], 0)
