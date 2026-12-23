"""With FSRS on, an uploaded answer against Anki's own scheduler answering the same card at the same time."""

import pytest
from anki.cards import FSRSMemoryState

from conftest import DAY_MS, now_ms, review

# A preset's own FSRS-6 parameters and target, not the defaults, to see that they're the ones used. The last is the decay.
PARAMS = [0.4, 1.5, 3.0, 9.0, 6.0, 0.9, 2.9, 0.002, 1.8, 0.2, 0.8, 1.5, 0.07, 0.3, 1.6, 0.6, 1.9, 0.5, 0.1, 0.07, 0.2]
RETENTION = 0.85


def _card(anki, kind):
    with anki.open() as col:
        col.set_config("fsrs", True)
        preset = col.decks.config_dict_for_deck_id(1)
        preset["fsrsParams6"], preset["desiredRetention"] = PARAMS, RETENTION
        col.decks.update_config(preset)
    if kind == "new":
        return anki.add_new_card()
    card_id = anki.add_review_card(ivl=10)
    with anki.open() as col:
        card = col.get_card(card_id)
        card.memory_state = FSRSMemoryState(stability=10.0, difficulty=5.0)
        card.desired_retention = RETENTION
        card.last_review_time = now_ms() // 1000 - 10 * 86400
        col.update_card(card)
    return card_id


def _scheduling(anki, card_id, days_later=0):
    """What Anki knows about the card, with its dates moved back by `days_later`."""
    with anki.open() as col:
        card = col.get_card(card_id)
        history = col.db.all("select ease, ivl, lastIvl, factor, type from revlog where cid = ? order by id", card_id)
        return {
            "type": card.type,
            "queue": card.queue,
            "interval": card.ivl,
            "due": card.due - days_later if card.queue == 2 else None,
            "stability": round(card.memory_state.stability, 4),
            "difficulty": round(card.memory_state.difficulty, 4),
            "retention": round(card.desired_retention, 2),
            "decay": round(card.decay, 4),
            "days_since_review": round((now_ms() / 1000 - card.last_review_time) / 86400) + days_later,
            "revlog": [tuple(row) for row in history],
        }


def _both(anki, device, record_bundle, tmp_path, kind, ratings, days_late):
    """(the server's card, Anki's own) after the same answers, given `days_late` days before they were uploaded."""
    card_id = _card(anki, kind)
    reference = anki.copy(tmp_path / "reference")  # the same card ID, so Anki adds the same random "fuzz"
    record_bundle([card_id], days_ago=days_late + 1)
    with anki.open() as col:
        day_start_ms = (col.sched.day_cutoff - 86400) * 1000
    at = now_ms() - days_late * DAY_MS
    if not days_late:
        at = max(day_start_ms + 1, at - 6 * 3600 * 1000)  # hours ago, but still today

    answers = [review(card_id, rating, answered_at_ms=at + i) for i, rating in enumerate(ratings)]
    assert device.upload(*answers) == [("applied", None)] * len(ratings)

    # Anki answering on the day itself. It only answers "now", which is the same as answering a card whose past is
    # `days_late` days nearer, and counting the result from that day.
    if days_late and kind != "new":
        with reference.open() as col:
            card = col.get_card(card_id)
            card.last_review_time += days_late * 86400
            card.due += days_late
            col.update_card(card)
    for rating in ratings:
        reference.answer(card_id, rating)

    return _scheduling(anki, card_id), _scheduling(reference, card_id, days_late)


@pytest.mark.parametrize(
    "kind, ratings",
    [("review", [1]), ("review", [2]), ("review", [3]), ("review", [4]), ("review", [1, 3]), ("new", [3, 3]), ("new", [4])],
)
def test_an_answer_uploaded_the_same_day_is_scheduled_as_anki_would(anki, device, record_bundle, tmp_path, kind, ratings):
    server, ankis = _both(anki, device, record_bundle, tmp_path, kind, ratings, days_late=0)
    assert server == ankis
    assert (server["retention"], server["decay"]) == (RETENTION, PARAMS[-1])


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="Known fault: Anki takes the days since the last review to the upload, not to the answer, so with FSRS the "
    "stability and interval of a late upload are too high. docs/design.md, under Applying reviews",
)
@pytest.mark.parametrize("days_late", [1, 3])
@pytest.mark.parametrize("kind, ratings", [("review", [3]), ("review", [1, 3]), ("new", [3, 3])])
def test_an_answer_uploaded_a_day_or_more_late_is_scheduled_as_anki_would(
    anki, device, record_bundle, tmp_path, kind, ratings, days_late
):
    server, ankis = _both(anki, device, record_bundle, tmp_path, kind, ratings, days_late)
    assert server == ankis
