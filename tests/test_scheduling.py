"""An uploaded answer against Anki's own scheduler answering the same card on the day of the answer."""

import datetime
import math
import time
from types import SimpleNamespace

import pytest
from anki.cards import FSRSMemoryState

from conftest import DAY_MS, now_ms, review
from server import reviews as reviews_module

# A preset's own FSRS-6 parameters and target, not the defaults, to see that they're the ones used. The last is the decay.
PARAMS = [0.4, 1.5, 3.0, 9.0, 6.0, 0.9, 2.9, 0.002, 1.8, 0.2, 0.8, 1.5, 0.07, 0.3, 1.6, 0.6, 1.9, 0.5, 0.1, 0.07, 0.2]
RETENTION = 0.85
# A card in learning, or failed, with its next step still to come
IN_LEARNING = {"learning": ("new", 1), "relearning": ("review", 1)}


def _card(anki, kind, fsrs=True, days_ago=0):
    """A card that was like this `days_ago`. Its last review, if it had one, was 10 days before that."""
    card_id = _card_today(anki, kind, fsrs)
    _bring_nearer(anki, card_id, -days_ago)
    return card_id


def _card_today(anki, kind, fsrs):
    with anki.open() as col:
        col.set_config("fsrs", fsrs)
        preset = col.decks.config_dict_for_deck_id(1)
        preset["fsrsParams6"], preset["desiredRetention"] = PARAMS, RETENTION
        col.decks.update_config(preset)
    if kind in IN_LEARNING:
        before, rating = IN_LEARNING[kind]
        card_id = _card_today(anki, before, fsrs)
        anki.answer(card_id, rating)
        _bring_nearer(anki, card_id, -10)
        return card_id
    if kind == "new":
        return anki.add_new_card()

    card_id = anki.add_review_card(ivl=10)
    if kind == "no last review time, but a history":
        anki.answer(card_id, 3)
        _bring_nearer(anki, card_id, -10)
    with anki.open() as col:
        card = col.get_card(card_id)
        card.ivl, card.due = 10, col.sched.today
        card.memory_state = FSRSMemoryState(stability=10.0, difficulty=5.0) if fsrs else None
        card.desired_retention = RETENTION if fsrs else None
        card.last_review_time = now_ms() // 1000 - 10 * 86400
        if kind.startswith("no last review time"):
            card.last_review_time = None
        if kind == "no memory state":
            card.memory_state = None
        if "overdue" in kind:
            card.ivl = 5
            card.due -= 5
        if "early" in kind:
            card.ivl = 14
            card.due += 4
        col.update_card(card)
        if "filtered" in kind:
            deck = col.sched.get_or_create_filtered_deck(0)
            deck.config.search_terms[0].search = f"cid:{card_id}"
            col.sched.add_or_update_filtered_deck(deck)
            assert col.get_card(card_id).odid
    return card_id


def _bring_nearer(anki, card_id, days):
    """Moves everything that ever happened to the card by `days`, its history too. Only on a throwaway collection!"""
    with anki.open() as col:
        card = col.get_card(card_id)

        def later(due):
            return due + (days * 86400 if due > 10**9 else days)

        if card.last_review_time is not None:
            card.last_review_time += days * 86400
        if card.type != 0:
            if card.odid:
                card.odue = later(card.odue)
            if not card.odid or card.due > 10**9:  # otherwise it's the card's place in the filtered deck
                card.due = later(card.due)
        col.update_card(card)
        col.db.execute("update revlog set id = id + ? where cid = ?", days * DAY_MS, card_id)


def _scheduling(anki, card_id, days_ago=0):
    """What Anki knows about the card, seen from the day of its last answer, `days_ago`."""
    with anki.open() as col:
        card = col.get_card(card_id)
        history = col.db.all("select ease, ivl, lastIvl, factor, type from revlog where cid = ? order by id", card_id)

        def due(value):
            if value > 10**9:  # a time, for a step within the day
                return f"{round((value - card.last_review_time) / 5)} x 5 s after the answer"
            return value - (col.sched.today - days_ago) if value else 0

        return {
            "type": card.type,
            "queue": card.queue,
            "interval": card.ivl,
            "due": due(card.due),
            "original_due": due(card.odue),
            "in_filtered_deck": bool(card.odid),
            "ease": card.factor,
            "reviews": card.reps,
            "lapses": card.lapses,
            "steps_left": card.left,
            "position": card.original_position,
            "stability": card.memory_state and round(card.memory_state.stability, 4),
            "difficulty": card.memory_state and round(card.memory_state.difficulty, 4),
            "retention": card.desired_retention and round(card.desired_retention, 2),
            "decay": card.decay and round(card.decay, 4),
            "days_since_review": round((now_ms() / 1000 - card.last_review_time) / 86400) - days_ago,
            "revlog": [tuple(row) for row in history],
        }


def _anki_answers(anki, card_id, answers):
    """Anki answering each (rating, days ago) on its own day.

    It only answers "now", which is the same as answering a card whose past is that many days nearer. That was checked
    against Anki with its clock moved: docs/design.md, ANKI-9.
    """
    moved = 0
    for rating, days_ago in answers:
        _bring_nearer(anki, card_id, days_ago - moved)
        moved = days_ago
        anki.answer(card_id, rating)
    _bring_nearer(anki, card_id, -moved)


def _both(anki, device, record_bundle, tmp_path, card_id, answers, uploads=1):
    """(the server's card, Anki's own) after the same answers, (rating, days ago), all uploaded today."""
    reference = anki.copy(tmp_path / "reference")  # the same card ID, so Anki adds the same random "fuzz"
    record_bundle([card_id], days_ago=max(days for _, days in answers) + 1)
    with anki.open() as col:
        day_start_ms = (col.sched.day_cutoff - 86400) * 1000

    def when(i, days_ago):
        if days_ago:
            return now_ms() - days_ago * DAY_MS + i
        # Hours ago, but still today. Not in the day's first second: Anki saves whole seconds, so it counts as yesterday.
        return max(day_start_ms + 1000, now_ms() - 6 * 3600 * 1000) + i

    sent = [review(card_id, rating, answered_at_ms=when(i, days_ago)) for i, (rating, days_ago) in enumerate(answers)]
    size = math.ceil(len(sent) / uploads)
    for start in range(0, len(sent), size):
        part = sent[start : start + size]
        assert device.upload(*part) == [("applied", None)] * len(part)
    _anki_answers(reference, card_id, answers)

    last = answers[-1][1]
    return _scheduling(anki, card_id, last), _scheduling(reference, card_id, last)


@pytest.mark.parametrize(
    "kind, ratings",
    [("review", [1]), ("review", [2]), ("review", [3]), ("review", [4]), ("review", [1, 3]), ("new", [3, 3]), ("new", [4])],
)
def test_an_answer_uploaded_the_same_day_is_scheduled_as_anki_would(anki, device, record_bundle, tmp_path, kind, ratings):
    card_id = _card(anki, kind)
    server, ankis = _both(anki, device, record_bundle, tmp_path, card_id, [(rating, 0) for rating in ratings])
    assert server == {**ankis, "due": server["due"]}
    assert server["due"] == ankis["due"] or server["queue"] == 1  # Anki times a step within the day from the upload
    assert (server["retention"], server["decay"]) == (RETENTION, PARAMS[-1])


@pytest.mark.parametrize("fsrs", [True, False], ids=["FSRS", "SM-2"])
@pytest.mark.parametrize("days_late", [1, 3, 30])
@pytest.mark.parametrize(
    "kind, ratings",
    [
        ("new", [1]),
        ("new", [3, 3]),
        ("new", [4]),
        ("learning", [3, 3]),
        ("relearning", [1]),
        ("relearning", [3]),
        ("review", [1]),
        ("review", [2]),
        ("review", [3]),
        ("review", [4]),
        ("review", [1, 3]),
        ("overdue", [3]),
        ("overdue", [4]),
        ("early", [3]),
        ("early in a filtered deck", [3]),
        ("early in a filtered deck", [1]),
        ("overdue in a filtered deck", [3]),
        ("overdue in a filtered deck", [1, 3]),
        ("no last review time", [3]),
        ("no last review time, but a history", [3]),
        ("no memory state", [3]),
    ],
)
def test_a_late_answer_is_scheduled_as_anki_would_have_that_day(
    anki, device, record_bundle, tmp_path, kind, ratings, days_late, fsrs
):
    card_id = _card(anki, kind, fsrs, days_ago=days_late)
    server, ankis = _both(anki, device, record_bundle, tmp_path, card_id, [(rating, days_late) for rating in ratings])
    assert server == ankis


@pytest.mark.parametrize("fsrs", [True, False], ids=["FSRS", "SM-2"])
@pytest.mark.parametrize("uploads", [1, 2, 4])
@pytest.mark.parametrize("kind", ["new", "review", "overdue in a filtered deck"])
def test_late_answers_on_several_days_are_each_right(anki, device, record_bundle, tmp_path, kind, uploads, fsrs):
    card_id = _card(anki, kind, fsrs, days_ago=40)
    answers = [(1, 40), (3, 40), (3, 31), (4, 3)]
    server, ankis = _both(anki, device, record_bundle, tmp_path, card_id, answers, uploads)
    assert server == ankis


def test_the_stability_is_the_one_fsrs_gives_on_the_day_of_the_answer(anki, device, record_bundle):
    """Worked out by hand from FSRS-6's formula, without Anki."""
    card_id = _card(anki, "review", days_ago=3)
    record_bundle([card_id], days_ago=4)
    device.upload(review(card_id, 3, answered_at_ms=now_ms() - 3 * DAY_MS))

    stability, difficulty, decay = 10.0, 5.0, PARAMS[20]
    factor = 0.9 ** (-1 / decay) - 1

    def after(days):
        recall = (1 + factor * days / stability) ** -decay
        growth = math.exp(PARAMS[8]) * (11 - difficulty) * stability ** -PARAMS[9] * (math.exp(PARAMS[10] * (1 - recall)) - 1)
        return stability * (1 + growth)

    # The last review was 10 days before the answer, and 13 before the upload.
    assert _scheduling(anki, card_id)["stability"] == pytest.approx(after(10), abs=0.001)
    assert after(13) > after(10) + 1


def test_an_early_answer_is_logged_as_one_however_late_it_arrives(anki, device, record_bundle):
    card_id = _card(anki, "early in a filtered deck", fsrs=False, days_ago=30)  # due 4 days after that
    record_bundle([card_id], days_ago=31)
    device.upload(review(card_id, 3, answered_at_ms=now_ms() - 30 * DAY_MS))
    assert _scheduling(anki, card_id)["revlog"][0][-1] == 3


# The end of the day


def _end_of_day(anki, days_ago):
    """When that Anki day ended, in ms. Counted on the calendar, since the clocks may have changed."""
    with anki.open() as col:
        today_ends = datetime.datetime.fromtimestamp(col.sched.day_cutoff)
    return int((today_ends - datetime.timedelta(days=days_ago)).timestamp()) * 1000


@pytest.mark.parametrize("fsrs", [True, False], ids=["FSRS", "SM-2"])
def test_a_step_past_the_end_of_the_day_becomes_a_day_as_it_would_have_then(anki, device, record_bundle, fsrs):
    in_time, too_late = _card(anki, "new", fsrs), anki.add_new_card()
    record_bundle([in_time, too_late], days_ago=6)
    end = _end_of_day(anki, 3)
    # Good on a new card: the next step is 10 minutes, and up to 2.5 of "fuzz".
    device.upload(
        review(in_time, 3, answered_at_ms=end - 1000 * 1000), review(too_late, 3, answered_at_ms=end - 300 * 1000)
    )

    with anki.open() as col:
        card = col.get_card(in_time)
        assert (card.type, card.queue) == (1, 1)
        assert 600 <= card.due - (end // 1000 - 1000) <= 752
        card = col.get_card(too_late)
        assert (card.type, card.queue, card.due) == (1, 3, col.sched.today - 3 + 1)
        assert col.db.scalar("select ivl from revlog where cid = ?", too_late) == 1


@pytest.mark.parametrize("fsrs", [True, False], ids=["FSRS", "SM-2"])
def test_before_4_am_still_counts_as_the_day_before(anki, device, record_bundle, tmp_path, fsrs):
    before, after = _card(anki, "overdue", fsrs, days_ago=3), _card(anki, "overdue", fsrs, days_ago=3)
    # A last review at midday, so that only the answers are near the end of a day.
    with anki.open() as col:
        for card_id in (before, after):
            card = col.get_card(card_id)
            card.last_review_time = _midday(col.sched.day_cutoff, days_ago=13)
            col.update_card(card)
    reference = anki.copy(tmp_path / "reference")
    record_bundle([before, after], days_ago=6)
    end = _end_of_day(anki, 3)
    device.upload(review(before, 3, answered_at_ms=end - 1000), review(after, 3, answered_at_ms=end + 1000))
    _anki_answers(reference, before, [(3, 3)])
    _anki_answers(reference, after, [(3, 2)])

    for card_id, days in ((before, 3), (after, 2)):
        server, ankis = _scheduling(anki, card_id, days), _scheduling(reference, card_id, days)
        assert server == {**ankis, "days_since_review": server["days_since_review"]}


def _midday(day_cutoff, days_ago):
    return int((datetime.datetime.fromtimestamp(day_cutoff) - datetime.timedelta(days=days_ago, hours=16)).timestamp())


def test_the_days_end_when_the_clocks_change(monkeypatch):
    # New York's clocks went back from 2 am to 1 am on November 1, 2026. Until then, Anki expects the day to end at 4 am
    # by the old clock.
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        def utc(*moment):
            return int(datetime.datetime(2026, *moment, tzinfo=datetime.timezone.utc).timestamp())

        def ends(moment):
            return reviews_module._day_end(moment * 1000, rollover=4)

        assert ends(utc(10, 31, 7, 59)) == utc(10, 31, 8)  # 3:59 am, summer time
        assert ends(utc(10, 31, 8)) == utc(11, 1, 8)
        assert ends(utc(11, 1, 5)) == utc(11, 1, 8)  # 1 am, summer time
        assert ends(utc(11, 1, 8, 30)) == utc(11, 1, 9)  # 3:30 am, winter time
        assert ends(utc(11, 1, 9)) == utc(11, 2, 9)

        col = SimpleNamespace(
            sched=SimpleNamespace(day_cutoff=utc(11, 3, 9)),
            get_preferences=lambda: SimpleNamespace(scheduling=SimpleNamespace(rollover=4)),
        )
        late = reviews_module._lateness(col, utc(10, 30, 20) * 1000)
        assert (late.days, late.seconds, late.day_left) == (3, 3 * 86400 + 3600, 12 * 3600)
        assert reviews_module._lateness(col, utc(11, 3, 8, 59) * 1000).days == 0
    finally:
        monkeypatch.undo()
        time.tzset()


# Around answers given in Anki


def test_a_late_answer_followed_by_one_in_anki(anki, device, record_bundle, tmp_path):
    card_id = _card(anki, "review", days_ago=30)
    reference = anki.copy(tmp_path / "reference")
    record_bundle([card_id], days_ago=31)
    at = now_ms() - 30 * DAY_MS
    assert device.upload(review(card_id, 3, answered_at_ms=at)) == [("applied", None)]
    anki.answer(card_id, 3)
    _anki_answers(reference, card_id, [(3, 30), (3, 0)])
    after = _scheduling(anki, card_id)
    assert after == _scheduling(reference, card_id)

    # Another late one from the same bundle comes after a review done elsewhere, and changes nothing.
    assert device.upload(review(card_id, 1, answered_at_ms=at + 5000)) == [("skipped", "reviewed_elsewhere")]
    assert _scheduling(anki, card_id) == after


# What it leaves behind


def test_a_late_answer_changes_no_more_than_anki_would(anki, device, record_bundle, tmp_path):
    """What the next sync would send, and that nothing is left to undo: that would bring the made-up dates back."""
    card_id, other = _card(anki, "overdue in a filtered deck", days_ago=3), anki.add_review_card(front="other")
    with anki.open() as col:
        for table in ("cards", "notes", "revlog"):
            col.db.execute(f"update {table} set usn = 5")
        untouched = col.db.first("select * from cards where id = ?", other)
    reference = anki.copy(tmp_path / "reference")

    def to_send(folder):
        with folder.open() as col:
            tables = ("cards", "notes", "revlog", "graves")
            return {table: col.db.scalar(f"select count() from {table} where usn = -1") for table in tables}

    record_bundle([card_id], days_ago=4)
    assert to_send(anki) == {"cards": 0, "notes": 0, "revlog": 0, "graves": 0}
    device.upload(review(card_id, 3, answered_at_ms=now_ms() - 3 * DAY_MS))
    reference.answer(card_id, 3)
    assert to_send(anki) == to_send(reference) == {"cards": 1, "notes": 0, "revlog": 1, "graves": 0}
    with anki.open() as col:
        assert col.db.first("select * from cards where id = ?", other) == untouched

        record = {"answered_at_ms": now_ms() - 2 * DAY_MS, "rating": 3, "time_taken_ms": 1}
        reviews_module._answer(col, col.get_card(other), record)
        assert col.undo_status().undo == ""
