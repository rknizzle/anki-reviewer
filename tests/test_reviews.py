import json
import signal
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest
from conftest import DAY_MS, KEY, Device, _Opened, now_ms, review

from server import reviews as reviews_module
from server.app import create_app
from server.config import Config
from server.ledger import Ledger

ROOT = Path(__file__).resolve().parent.parent


def test_an_answer_reaches_anki_with_its_time_and_duration(anki, device, record_bundle):
    card = anki.add_review_card()
    record_bundle([card])
    at = now_ms() - 5000

    assert device.upload(review(card, 3, answered_at_ms=at)) == [("applied", None)]

    with anki.open() as col:
        assert col.db.all("select id, ease, time from revlog") == [[at, 3, 4200]]
    after = anki.card(card)
    assert after.ivl > 10 and after.due == anki.today() + after.ivl


@pytest.mark.parametrize("rating", [1, 2, 3, 4])
def test_each_rating_is_the_one_anki_records(anki, device, record_bundle, rating):
    card = anki.add_review_card()
    record_bundle([card])
    device.upload(review(card, rating))
    assert [r for _, r in anki.revlog(card)] == [rating]


def test_the_same_upload_twice_counts_once(anki, device, record_bundle):
    card = anki.add_review_card()
    record_bundle([card])
    answer = review(card)

    assert device.upload(answer) == [("applied", None)]
    first = anki.card(card)
    assert device.upload(answer) == [("duplicate", None)]

    assert len(anki.revlog(card)) == 1
    assert (anki.card(card).ivl, anki.card(card).due) == (first.ivl, first.due)


def test_the_same_review_twice_in_one_upload_counts_once(anki, device, record_bundle):
    card = anki.add_review_card()
    record_bundle([card])
    answer = review(card)
    assert device.upload(answer, answer) == [("applied", None), ("duplicate", None)]
    assert len(anki.revlog(card)) == 1


def test_the_same_upload_at_the_same_moment_counts_once(anki, device, record_bundle):
    cards = [anki.add_review_card(front=str(i)) for i in range(10)]
    record_bundle(cards)
    answers = [review(card) for card in cards]
    results = []
    threads = [threading.Thread(target=lambda: results.append(device.upload(*answers))) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    statuses = sorted(status for result in results for status, _ in result)
    assert statuses == ["applied"] * 10 + ["duplicate"] * 30
    assert all(len(anki.revlog(card)) == 1 for card in cards)


# Stopping between Anki's write and the ledger's


@pytest.mark.parametrize("killed_in, in_anki", [("finish", [1, 1, 0]), ("_count_due_from_answer", [1, 0, 0])])
def test_a_server_killed_after_ankis_write_counts_once(anki, device, record_bundle, ledger_rows, killed_in, in_anki):
    """A real process, killed without warning, on an upload that is also 3 days late."""
    cards = [anki.add_review_card(front=str(i)) for i in range(3)]
    record_bundle(cards, days_ago=4)
    at = now_ms() - 3 * DAY_MS
    answers = [review(card, answered_at_ms=at) for card in cards]
    script = f"""
import json, os, signal, sys
from pathlib import Path
from server import ledger, reviews
from server.ankiweb import AnkiWeb
from server.config import Config
folder, body = Path(sys.argv[1]), json.loads(sys.argv[2])
calls = []
owner = ledger.Ledger if {killed_in!r} == "finish" else reviews
real = getattr(owner, {killed_in!r})
def die_on_the_second(*args):
    calls.append(1)
    if len(calls) == 2:
        os.kill(os.getpid(), signal.SIGKILL)
    return real(*args)
setattr(owner, {killed_in!r}, die_on_the_second)
reviews.apply_upload(folder, reviews.parse_upload(body), AnkiWeb(Config("key", folder, folder)))
"""
    body = json.dumps({"device_id": "t4-1", "reviews": answers})
    done = subprocess.run([sys.executable, "-W", "ignore", "-c", script, str(anki.folder), body], cwd=ROOT)
    assert done.returncode == -signal.SIGKILL
    assert [row["state"] for row in ledger_rows()] == ["applied", "pending"]
    assert [len(anki.revlog(card)) for card in cards] == in_anki

    assert device.upload(*answers) == [("duplicate", None), ("applied", None), ("applied", None)]
    assert [len(anki.revlog(card)) for card in cards] == [1, 1, 1]
    assert [row["state"] for row in ledger_rows()] == ["applied"] * 3
    assert [row["revlog_id"] for row in ledger_rows()] == [anki.revlog(card)[0][0] for card in cards]
    for card in cards:
        assert anki.card(card).due == anki.today() - 3 + anki.card(card).ivl
    assert device.upload(*answers) == [("duplicate", None)] * 3


@pytest.mark.parametrize("fsrs", [True, False], ids=["FSRS", "SM-2"])
def test_a_server_killed_at_any_point_of_a_late_answer_never_leaves_a_moved_card(anki, record_bundle, tmp_path, fsrs):
    """A process killed before each of its calls to Anki in turn, on a card in a filtered deck answered 3 days late."""
    card = anki.add_review_card()
    with anki.open() as col:
        col.set_config("fsrs", fsrs)
        due_4_days_ago = col.get_card(card)
        due_4_days_ago.due -= 4
        due_4_days_ago.last_review_time = now_ms() // 1000 - 14 * 86400
        col.update_card(due_4_days_ago)
        deck = col.sched.get_or_create_filtered_deck(0)
        deck.config.search_terms[0].search = f"cid:{card}"
        col.sched.add_or_update_filtered_deck(deck)
    record_bundle([card], days_ago=4)
    body = {"device_id": "t4-1", "reviews": [review(card, answered_at_ms=now_ms() - 3 * DAY_MS)]}
    copies = tmp_path / "copies"
    copies.mkdir()
    script = """
import itertools, json, os, shutil, signal, sys
from pathlib import Path
from server import reviews
from server.ankiweb import AnkiWeb
from server.config import Config
from anki._backend import RustBackend
folder, copies, upload = Path(sys.argv[1]), Path(sys.argv[2]), reviews.parse_upload(json.loads(sys.argv[3]))
names = ("_run_command", "_db_command")  # every way into Anki: its own calls, and SQL with begin and commit
real = {name: getattr(RustBackend, name) for name in names}
for last_call in itertools.count():
    copy = copies / str(last_call)
    shutil.copytree(folder, copy)
    child = os.fork()
    if child == 0:
        calls = itertools.count()
        def die_in_time(call):
            def checked(*args):
                if next(calls) == last_call:
                    os.kill(os.getpid(), signal.SIGKILL)
                return call(*args)
            return checked
        for name in names:
            setattr(RustBackend, name, die_in_time(real[name]))
        reviews.apply_upload(copy, upload, AnkiWeb(Config("key", copy, copy)))
        os._exit(0)
    _, status = os.waitpid(child, 0)
    if not os.WIFSIGNALED(status):
        sys.exit(status)
"""
    command = [sys.executable, "-W", "ignore", "-c", script, str(anki.folder), str(copies), json.dumps(body)]
    subprocess.run(command, cwd=ROOT, check=True)

    def everything(folder):
        """The card and its history, in full except for when the card was changed."""
        with _Opened(str(folder / "collection.anki2")) as col:
            row = col.db.first("select * from cards where id = ?", card)
            changed, columns = row[4], row[:4] + row[5:]
            return (columns, col.db.all("select * from revlog")), changed

    # The last copy is the one where nothing went wrong.
    *killed, whole = sorted(copies.iterdir(), key=lambda copy: int(copy.name))
    before, changed = everything(anki.folder)
    after, _ = everything(whole)
    assert (len(before[1]), len(after[1])) == (0, 1)

    found = []
    for copy in killed:
        state, now_changed = everything(copy)
        assert state in (before, after), f"killed before call {copy.name}"
        assert state == after or now_changed == changed
        found.append(state == after)
        # Sent again, it's there once, and right.
        with_a_new_server = Device(create_app(Config(KEY, copy, tmp_path / "cache")).test_client())
        reply = with_a_new_server.post("/api/v1/reviews", body)
        assert reply.json["results"][0]["status"] in ("applied", "duplicate")
        assert everything(copy)[0] == after
    # It went from one to the other once, somewhere on the way.
    assert found == sorted(found) and set(found) == {True, False} and len(found) > 20


def _fail_once(monkeypatch, owner, name):
    real = getattr(owner, name)

    def fail(*args, **kwargs):
        monkeypatch.setattr(owner, name, real)
        raise RuntimeError("stopped here")

    monkeypatch.setattr(owner, name, fail)


def test_a_review_stopped_before_ankis_write_is_applied_next_time(anki, device, record_bundle, monkeypatch):
    card = anki.add_review_card()
    record_bundle([card])
    answer = review(card)
    _fail_once(monkeypatch, reviews_module, "_answer")
    reply = device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [answer]})
    assert (reply.status_code, reply.json["error"]) == (500, "internal_error")
    assert anki.revlog(card) == []

    assert device.upload(answer) == [("applied", None)]
    assert len(anki.revlog(card)) == 1


def test_recovery_works_when_the_time_was_corrected(anki, device, record_bundle, monkeypatch):
    # A time in the future becomes "now", which is a different time when the upload is sent again.
    card = anki.add_review_card()
    record_bundle([card])
    answer = review(card, answered_at_ms=now_ms() + 9 * DAY_MS)
    _fail_once(monkeypatch, Ledger, "finish")
    assert device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [answer]}).status_code == 500
    monkeypatch.setattr(reviews_module, "_now_ms", lambda: now_ms() + 60_000)

    assert device.upload(answer) == [("applied", None)]
    assert len(anki.revlog(card)) == 1


def test_recovery_doesnt_mistake_another_review_for_the_lost_one(anki, device, record_bundle, monkeypatch):
    # Fail, fail at the same millisecond: the second stops before Anki's write, and the first's row must not count
    # as it.
    card = anki.add_review_card()
    record_bundle([card])
    at = now_ms() - 5000
    first, second = review(card, 1, answered_at_ms=at), review(card, 1, answered_at_ms=at)
    assert device.upload(first) == [("applied", None)]
    _fail_once(monkeypatch, reviews_module, "_answer")
    assert device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [second]}).status_code == 500

    assert device.upload(second) == [("applied", None)]
    assert anki.revlog(card) == [(at, 1), (at + 1, 1)]


def test_recovery_leaves_a_due_date_the_user_changed_since(anki, device, record_bundle, monkeypatch):
    card = anki.add_review_card()
    record_bundle([card], days_ago=4)
    answer = review(card, answered_at_ms=now_ms() - 3 * DAY_MS)
    _fail_once(monkeypatch, Ledger, "finish")
    assert device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [answer]}).status_code == 500
    with anki.open() as col:
        col.sched.set_due_date([card], "50")

    assert device.upload(answer) == [("applied", None)]
    assert anki.card(card).due == anki.today() + 50


# Order and lateness


def test_failing_then_passing_applies_both_in_order(anki, device, record_bundle):
    card = anki.add_review_card()
    record_bundle([card])
    at = now_ms() - 60_000
    answers = [review(card, 1, answered_at_ms=at), review(card, 3, answered_at_ms=at + 30_000)]

    assert device.upload(*answers) == [("applied", None)] * 2

    assert anki.revlog(card) == [(at, 1), (at + 30_000, 3)]
    after = anki.card(card)
    assert (after.type, after.lapses, after.ivl) == (2, 1, 1)


def test_a_new_card_goes_through_its_steps_in_one_upload(anki, device, record_bundle):
    card = anki.add_new_card()
    record_bundle([card])
    assert device.upload(review(card, 3), review(card, 3)) == [("applied", None)] * 2
    assert anki.card(card).type == 2


def test_an_upload_3_days_late_counts_from_the_day_it_was_answered(anki, device, record_bundle):
    passed, failed_first = anki.add_review_card(front="a"), anki.add_review_card(front="b")
    record_bundle([passed, failed_first], days_ago=4)
    at = now_ms() - 3 * DAY_MS

    device.upload(
        review(passed, 3, answered_at_ms=at),
        review(failed_first, 1, answered_at_ms=at + 1000),
        review(failed_first, 3, answered_at_ms=at + 2000),
    )

    assert anki.revlog(passed) == [(at, 3)]
    assert anki.revlog(failed_first) == [(at + 1000, 1), (at + 2000, 3)]
    today = anki.today()
    assert anki.card(passed).due == today - 3 + anki.card(passed).ivl
    assert anki.card(failed_first).due == today - 3 + 1


# Today's limits


def _limit(anki, deck_name, new, reviews):
    with anki.open() as col:
        conf = col.decks.add_config(deck_name)
        conf["new"]["perDay"], conf["rev"]["perDay"] = new, reviews
        col.decks.update_config(conf)
        deck = col.decks.get(col.decks.id(deck_name))
        deck["conf"] = conf["id"]
        col.decks.save(deck)


def _studied_today(anki, *deck_names):
    """[(new, reviews)] for each deck."""
    with anki.open() as col:
        counts = [col._backend.counts_for_deck_today(col.decks.id_for_name(name)) for name in deck_names]
        return [(count.new, count.review) for count in counts]


def test_late_new_cards_leave_the_days_new_cards_alone(anki, device, record_bundle, fake_renderer):
    _limit(anki, "A", 3, 100)
    cards = [anki.add_new_card("A", f"n{i}") for i in range(8)]
    record_bundle(cards[:3], days_ago=2)
    at = now_ms() - DAY_MS

    # Both learning steps of each card.
    answers = [review(card, 3, answered_at_ms=at + i) for i, card in enumerate(cards[:3] * 2)]
    assert device.upload(*answers) == [("applied", None)] * 6

    assert [anki.card(card).type for card in cards[:3]] == [2, 2, 2]
    kinds = [anki.card(int(card["card_id"])).type for card in device.make_bundle()["cards"]]
    assert kinds.count(0) == 3


def test_late_reviews_leave_the_days_reviews_alone(anki, device, record_bundle, fake_renderer):
    _limit(anki, "A", 0, 3)
    cards = [anki.add_review_card("A", f"r{i}") for i in range(8)]
    record_bundle(cards[:3], days_ago=2)
    at = now_ms() - DAY_MS

    # The first is failed, then passed.
    late = [review(cards[0], 1, answered_at_ms=at)]
    late += [review(card, 3, answered_at_ms=at + 1000) for card in cards[:3]]
    assert device.upload(*late) == [("applied", None)] * 4

    sent = {int(card["card_id"]) for card in device.make_bundle()["cards"]}
    # The failed card's new interval is a day, so it's due again today.
    assert len(sent) == 3 and not sent & set(cards[1:3])


def test_late_answers_in_a_subdeck_leave_its_parents_limits_alone(anki, device, record_bundle, fake_renderer):
    _limit(anki, "A", 2, 3)
    _limit(anki, "A::Sub", 50, 50)
    new = [anki.add_new_card("A::Sub", f"n{i}") for i in range(6)]
    due = [anki.add_review_card("A::Sub", f"r{i}") for i in range(8)]

    def kinds():
        found = [anki.card(int(card["card_id"])).type for card in device.make_bundle()["cards"]]
        return found.count(0), found.count(2)

    untouched = kinds()
    assert sum(untouched) == 3
    record_bundle(new[:2] + due[:3], days_ago=2)
    at = now_ms() - DAY_MS
    late = [review(card, 4, answered_at_ms=at + i) for i, card in enumerate(new[:2] + due[:3])]
    assert device.upload(*late) == [("applied", None)] * 5

    assert _studied_today(anki, "A", "A::Sub") == [(0, 0), (0, 0)]
    assert kinds() == untouched


def test_only_the_late_answers_come_off_todays_counts(anki, device, record_bundle):
    new = [anki.add_new_card("A::Sub", f"n{i}") for i in range(3)]
    due = [anki.add_review_card("A::Sub", f"r{i}") for i in range(3)]
    in_anki = [anki.add_new_card("A::Sub", "x"), anki.add_review_card("A", "y")]
    record_bundle(new + due, days_ago=2)
    for card in in_anki:
        anki.answer(card, 3)
    assert _studied_today(anki, "A", "A::Sub") == [(1, 1), (1, 0)]

    late = now_ms() - DAY_MS
    device.upload(*[review(card, 3, answered_at_ms=late) for card in new[:2] + due[:2]])
    assert _studied_today(anki, "A", "A::Sub") == [(1, 1), (1, 0)]

    # Answers given today do count.
    device.upload(review(new[2], 3), review(due[2], 3))
    assert _studied_today(anki, "A", "A::Sub") == [(2, 2), (2, 1)]


@pytest.mark.parametrize("reschedule", [True, False])
def test_a_late_answer_in_a_filtered_deck_comes_off_that_decks_counts(anki, device, record_bundle, reschedule):
    cards = [anki.add_new_card("A", "n"), anki.add_review_card("A", "r")]
    anki.answer(anki.add_review_card("A", "today"), 3)
    with anki.open() as col:
        deck = col.sched.get_or_create_filtered_deck(0)
        deck.name = "Filtered"
        deck.config.reschedule = reschedule
        deck.config.search_terms[0].search = f"cid:{cards[0]},{cards[1]}"
        col.sched.add_or_update_filtered_deck(deck)
    record_bundle(cards, days_ago=2)

    late = now_ms() - DAY_MS
    assert device.upload(*[review(card, 3, answered_at_ms=late) for card in cards]) == [("applied", None)] * 2

    assert _studied_today(anki, "A", "Filtered") == [(0, 1), (0, 0)]


def test_a_crash_before_the_counts_are_corrected_undoes_the_answer_too(anki, device, record_bundle, monkeypatch):
    card = anki.add_review_card("A")
    record_bundle([card], days_ago=4)
    answer = review(card, answered_at_ms=now_ms() - 3 * DAY_MS)
    _fail_once(monkeypatch, reviews_module, "_uncount_today")
    assert device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [answer]}).status_code == 500
    assert anki.revlog(card) == [] and _studied_today(anki, "A") == [(0, 0)]

    assert device.upload(answer) == [("applied", None)]
    assert len(anki.revlog(card)) == 1
    assert anki.card(card).due == anki.today() - 3 + anki.card(card).ivl
    assert _studied_today(anki, "A") == [(0, 0)]


@pytest.mark.parametrize("sent, expected", [("future", "now"), ("before the bundle", "made"), ("1970", "made")])
def test_an_impossible_time_is_corrected(anki, device, record_bundle, ledger_rows, sent, expected):
    card = anki.add_review_card()
    record_bundle([card], days_ago=2)
    before = now_ms()
    at = {"future": before + DAY_MS, "before the bundle": before - 9 * DAY_MS, "1970": 0}[sent]

    assert device.upload(review(card, answered_at_ms=at, time_exact=False)) == [("applied", None)]

    (recorded, _), = anki.revlog(card)
    target = before if expected == "now" else before - 2 * DAY_MS
    assert abs(recorded - target) < 5000 and recorded <= now_ms()
    assert ledger_rows()[0]["device_answered_at_ms"] == at


# Reviews done somewhere else


def test_a_review_done_elsewhere_after_the_download_wins(anki, device, record_bundle, ledger_rows):
    card, other = anki.add_review_card(front="a"), anki.add_review_card(front="b")
    record_bundle([card, other])
    anki.answer(card, 4)
    elsewhere = anki.card(card)

    assert device.upload(review(card, 1), review(other)) == [("skipped", "reviewed_elsewhere"), ("applied", None)]

    assert [r for _, r in anki.revlog(card)] == [4]
    assert anki.card(card).due == elsewhere.due
    row = ledger_rows()[0]
    assert (row["state"], row["reason"], row["rating"], row["card_id"]) == ("skipped", "reviewed_elsewhere", 1, card)


def test_a_review_done_elsewhere_before_the_download_doesnt_matter(anki, device, record_bundle):
    card = anki.add_review_card()
    anki.answer(card, 1)
    record_bundle([card])
    assert device.upload(review(card)) == [("applied", None)]


def test_the_devices_own_reviews_never_count_as_elsewhere(anki, device, record_bundle):
    card = anki.add_review_card()
    record_bundle([card], "b1", days_ago=3)
    at = now_ms() - 2 * DAY_MS
    # Two uploads from one bundle, then a later bundle, then a late review from the first.
    assert device.upload(review(card, 1, "b1", at)) == [("applied", None)]
    assert device.upload(review(card, 3, "b1", at + 1000)) == [("applied", None)]
    record_bundle([card], "b2", days_ago=1)
    assert device.upload(review(card, 1, "b2")) == [("applied", None)]
    assert device.upload(review(card, 3, "b1", at + 2000)) == [("applied", None)]
    assert len(anki.revlog(card)) == 4


def test_log_entries_that_arent_reviews_dont_lose_the_devices_answer(anki, device, record_bundle):
    card = anki.add_review_card()
    record_bundle([card])
    with anki.open() as col:
        col.sched.set_due_date([card], "0")
        deck = col.sched.get_or_create_filtered_deck(0)
        deck.config.reschedule = False
        deck.config.search_terms[0].search = f"cid:{card}"
        col.sched.add_or_update_filtered_deck(deck)
    anki.answer(card, 3)
    assert [r for _, r in anki.revlog(card)] == [0, 3]

    assert device.upload(review(card)) == [("applied", None)]


# Reviews that can't be applied


def test_suspended_missing_and_unknown_cards(anki, device, record_bundle, ledger_rows):
    suspended, deleted, unlisted = (anki.add_review_card(front=str(i)) for i in range(3))
    record_bundle([suspended, deleted])
    with anki.open() as col:
        col.sched.suspend_cards([suspended])
        col.remove_notes([col.get_card(deleted).nid])
    answers = [review(suspended), review(deleted), review(unlisted), review(suspended, bundle_id="nope")]
    expected = [
        ("skipped", "suspended"),
        ("rejected", "card_missing"),
        ("rejected", "unknown_bundle"),
        ("rejected", "unknown_bundle"),
    ]

    assert device.upload(*answers) == expected

    assert anki.card(suspended).queue == -1
    rows = ledger_rows()
    assert [(row["state"], row["reason"]) for row in rows] == expected
    assert [row["review_id"] for row in rows] == [a["review_id"] for a in answers]
    assert device.upload(*answers) == [("duplicate", None)] * 4


@pytest.mark.parametrize("rating", [0, 5, -1])
def test_a_bad_rating_is_rejected_and_the_rest_applied(anki, device, record_bundle, ledger_rows, rating):
    card, other = anki.add_review_card(front="a"), anki.add_review_card(front="b")
    record_bundle([card, other])
    assert device.upload(review(card, rating), review(other)) == [("rejected", "bad_rating"), ("applied", None)]
    assert anki.revlog(card) == []
    assert (ledger_rows()[0]["rating"], ledger_rows()[0]["reason"]) == (rating, "bad_rating")


def test_a_buried_card_still_takes_its_answer(anki, device, record_bundle):
    card = anki.add_review_card()
    record_bundle([card])
    with anki.open() as col:
        col.sched.bury_cards([card])
    assert device.upload(review(card)) == [("applied", None)]


def test_an_answer_in_a_cramming_deck_leaves_the_schedule_alone(anki, device, record_bundle):
    card = anki.add_review_card()
    with anki.open() as col:
        deck = col.sched.get_or_create_filtered_deck(0)
        deck.config.reschedule = False
        deck.config.search_terms[0].search = f"cid:{card}"
        col.sched.add_or_update_filtered_deck(deck)
    record_bundle([card], days_ago=4)
    assert device.upload(review(card, answered_at_ms=now_ms() - 3 * DAY_MS)) == [("applied", None)]
    assert (anki.card(card).due, anki.card(card).ivl) == (anki.today(), 10)


_GOOD = {
    "review_id": uuid.uuid4().hex, "bundle_id": "b1", "card_id": "1", "rating": 3,
    "answered_at_ms": 1790000000000, "time_exact": True, "time_taken_ms": 1,
}  # fmt: skip


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        {"reviews": []},
        {"device_id": "", "reviews": []},
        {"device_id": "x" * 65, "reviews": []},
        {"device_id": "\ud800", "reviews": []},
        {"device_id": 1, "reviews": []},
        {"device_id": "t4-1"},
        {"device_id": "t4-1", "reviews": {}},
        {"device_id": "t4-1", "reviews": [1]},
        {"device_id": "t4-1", "reviews": [_GOOD] * 201},
    ],
)
def test_a_badly_formed_upload_is_400(device, body):
    reply = device.post("/api/v1/reviews", body)
    assert (reply.status_code, reply.json["error"]) == (400, "bad_request")


@pytest.mark.parametrize(
    "field, value",
    [
        ("review_id", "ABC"),
        ("review_id", "0123456789ABCDEF" * 2 + "g"),
        ("bundle_id", ""),
        ("bundle_id", "../b1"),
        ("card_id", 1),
        ("card_id", "1.5"),
        ("card_id", "9" * 19),
        ("rating", "3"),
        ("rating", 3.0),
        ("rating", True),
        ("rating", None),
        ("answered_at_ms", 10**30),
        ("time_exact", 1),
        ("time_taken_ms", -1),
    ]
    + [(name, "missing") for name in _GOOD],
)
def test_one_badly_formed_review_applies_nothing(anki, device, record_bundle, ledger_rows, field, value):
    card = anki.add_review_card()
    record_bundle([card])
    bad = {**review(card), field: value}
    if value == "missing":
        del bad[field]
    reply = device.post("/api/v1/reviews", {"device_id": "t4-1", "reviews": [review(card), bad]})
    assert (reply.status_code, reply.json["error"]) == (400, "bad_request")
    assert anki.revlog(card) == [] and ledger_rows() == []


def test_a_very_long_answer_time_is_accepted(anki, device, record_bundle):
    card = anki.add_review_card()
    record_bundle([card])
    assert device.upload(review(card, time_taken_ms=2**40)) == [("applied", None)]


def test_an_empty_upload_is_fine(device):
    assert device.upload() == []
