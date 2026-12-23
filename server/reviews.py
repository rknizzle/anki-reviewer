"""Applying the device's answers to Anki, each exactly once."""

import datetime
import logging
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from anki.cards import Card
from anki.collection import Collection
from anki.consts import CARD_TYPE_REV, QUEUE_TYPE_SUSPENDED
from anki.errors import NotFoundError
from anki.scheduler.v3 import CardAnswer, SchedulingState
from anki.scheduler_pb2 import CountsForDeckTodayResponse

from server.ankiweb import AnkiWeb
from server.collection import open_collection
from server.errors import BadRequest
from server.ledger import APPLIED, PENDING, REJECTED, SKIPPED, Ledger

log = logging.getLogger(__name__)

MAX_REVIEWS = 200
_MAX_INT64 = 2**63 - 1
_MAX_UINT32 = 2**32 - 1
_DAY_S = 86400
_RATINGS = {1: CardAnswer.AGAIN, 2: CardAnswer.HARD, 3: CardAnswer.GOOD, 4: CardAnswer.EASY}


@dataclass(frozen=True)
class Review:
    review_id: str
    bundle_id: str
    card_id: int
    rating: int
    answered_at_ms: int
    time_exact: bool
    time_taken_ms: int


@dataclass(frozen=True)
class Upload:
    device_id: str
    reviews: List[Review]


# Checking the request


def parse_upload(body: object) -> Upload:
    """Checks the whole request before anything is applied. Raises BadRequest."""
    if not isinstance(body, dict):
        raise BadRequest("The request must be a JSON object.")
    device_id = _field(body, "device_id", str, "the request")
    if not 1 <= len(device_id) <= 64 or not _is_unicode(device_id):
        raise BadRequest("device_id must be 1 to 64 characters.")
    reviews = _field(body, "reviews", list, "the request")
    if len(reviews) > MAX_REVIEWS:
        raise BadRequest(f"An upload can hold at most {MAX_REVIEWS} reviews.")
    return Upload(device_id, [_parse_review(item, f"reviews[{i}]") for i, item in enumerate(reviews)])


def _parse_review(item: object, where: str) -> Review:
    if not isinstance(item, dict):
        raise BadRequest(f"{where} must be a JSON object.")
    review = Review(
        review_id=_field(item, "review_id", str, where),
        bundle_id=_field(item, "bundle_id", str, where),
        card_id=_card_id(_field(item, "card_id", str, where), where),
        rating=_field(item, "rating", int, where),
        answered_at_ms=_field(item, "answered_at_ms", int, where),
        time_exact=_field(item, "time_exact", bool, where),
        time_taken_ms=_field(item, "time_taken_ms", int, where),
    )
    if not re.fullmatch(r"[0-9a-f]{32}", review.review_id):
        raise BadRequest(f"review_id in {where} must be 32 lowercase hex digits.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", review.bundle_id):
        raise BadRequest(f"bundle_id in {where} isn't a bundle ID.")
    if review.time_taken_ms < 0:
        raise BadRequest(f"time_taken_ms in {where} can't be negative.")
    return review


def _field(item: dict, name: str, kind: type, where: str):
    if name not in item:
        raise BadRequest(f"{name} is missing from {where}.")
    value = item[name]
    # type() rather than isinstance(), because True is an int in Python.
    if type(value) is not kind:
        raise BadRequest(f"{name} in {where} has the wrong type.")
    if kind is int and abs(value) > _MAX_INT64:
        raise BadRequest(f"{name} in {where} is too large.")
    return value


def _card_id(text: str, where: str) -> int:
    if not re.fullmatch(r"[0-9]{1,19}", text) or int(text) > _MAX_INT64:
        raise BadRequest(f"card_id in {where} isn't a card ID.")
    return int(text)


def _is_unicode(text: str) -> bool:
    # JSON can hold half of a surrogate pair, which can't be stored.
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


# Applying it


def apply_upload(collection_dir: Path, upload: Upload, ankiweb: AnkiWeb) -> List[dict]:
    """Syncs, applies the reviews in order, syncs again, and returns one result for each review.

    If the first sync fails, this raises and applies nothing: without the reviews done elsewhere, a card reviewed on
    the phone would be answered twice. If the second fails, the reviews are in Anki all the same, and the next sync
    sends them.
    """
    # Everything, the ledger included, happens while the collection is open: a device that gave up waiting may
    # send the same upload again while the first is still being applied.
    # The syncs are in the same opening, so nothing can change the collection in between.
    with open_collection(collection_dir) as col, Ledger(collection_dir) as ledger:
        ankiweb.sync(col)
        results = []
        for review in upload.reviews:
            status, reason = _apply_once(col, ledger, upload.device_id, review)
            if status in (SKIPPED, REJECTED):
                log.warning("Review %s of card %s: %s, %s", review.review_id, review.card_id, status, reason)
            results.append({"review_id": review.review_id, "status": status, "reason": reason})
        if any(result["status"] == APPLIED for result in results):
            ankiweb.try_sync(col)
        return results


def _apply_once(col: Collection, ledger: Ledger, device_id: str, review: Review) -> Tuple[str, Optional[str]]:
    record = ledger.review(review.review_id)
    if record and record["state"] != PENDING:
        return "duplicate", None

    bundle_card = ledger.bundle_card(review.bundle_id, review.card_id)
    if record is None:
        now = _now_ms()
        made = bundle_card["created_at_ms"] if bundle_card else 0
        ledger.add_pending(
            review_id=review.review_id,
            device_id=device_id,
            bundle_id=review.bundle_id,
            card_id=review.card_id,
            rating=review.rating,
            # Saved because the search after a crash needs the exact time Anki was given.
            answered_at_ms=min(max(review.answered_at_ms, made), now),
            device_answered_at_ms=review.answered_at_ms,
            time_exact=review.time_exact,
            time_taken_ms=review.time_taken_ms,
            received_at_ms=now,
        )
        record = ledger.review(review.review_id)
    else:
        # The server stopped partway through this review last time. Did Anki get it? If so, it got all of it.
        revlog_id = _find_in_revlog(col, ledger, record)
        if revlog_id is not None:
            ledger.finish(review.review_id, APPLIED, None, revlog_id)
            return APPLIED, None

    state, reason, revlog_id = _apply(col, ledger, record, bundle_card)
    ledger.finish(review.review_id, state, reason, revlog_id)
    return state, reason


def _apply(
    col: Collection, ledger: Ledger, record: sqlite3.Row, bundle_card: Optional[sqlite3.Row]
) -> Tuple[str, Optional[str], Optional[int]]:
    """Returns the review's final state, reason and revlog id."""
    if record["rating"] not in _RATINGS:
        return REJECTED, "bad_rating", None
    if bundle_card is None:
        return REJECTED, "unknown_bundle", None
    try:
        card = col.get_card(record["card_id"])
    except NotFoundError:
        return REJECTED, "card_missing", None
    if _reviewed_elsewhere(col, ledger, card.id, bundle_card["last_revlog_id"]):
        return SKIPPED, "reviewed_elsewhere", None
    if card.queue == QUEUE_TYPE_SUSPENDED:
        return SKIPPED, "suspended", None
    return APPLIED, None, _answer(col, card, record)


def _reviewed_elsewhere(col: Collection, ledger: Ledger, card_id: int, last_revlog_id: int) -> bool:
    # Anki also logs things that aren't reviews: a changed due date has ease 0, and an answer in a cramming deck
    # that doesn't reschedule has type 3 and factor 0.
    newer = col.db.list(
        "select id from revlog where cid = ? and id > ? and ease > 0 and not (type = 3 and factor = 0)",
        card_id,
        last_revlog_id,
    )
    return bool(ledger.not_owned(card_id, newer))


def _answer(col: Collection, card: Card, record: sqlite3.Row) -> Optional[int]:
    """Answers the card and returns the id of the revlog row Anki added."""
    late = _lateness(col, record["answered_at_ms"])
    if late.days <= 0:
        return _submit(col, card, record)
    # All of it or none of it: if the server stops anywhere in here, SQLite drops the whole transaction.
    revlog_ids = []
    col.db.transact(lambda: revlog_ids.append(_answer_late(col, card, record, late)))
    return revlog_ids[0]


def _submit(col: Collection, card: Card, record: sqlite3.Row, late: Optional["_Lateness"] = None) -> Optional[int]:
    card.start_timer()  # build_answer() needs it. The real time is set below.
    answer = col.sched.build_answer(
        card=card, states=col._backend.get_scheduling_states(card.id), rating=_RATINGS[record["rating"]]
    )
    answer.answered_at_millis = record["answered_at_ms"]
    answer.milliseconds_taken = min(record["time_taken_ms"], _MAX_UINT32)
    if late:
        _keep_step_past_the_days_end(col, answer.new_state, late)
    before = set(col.db.list("select id from revlog where cid = ?", card.id))
    col.sched.answer_card(answer)
    added = set(col.db.list("select id from revlog where cid = ?", card.id)) - before
    return max(added) if added else None


# Answers from an earlier day
#
# Anki only answers as of now: it takes the days since the last review, and the next due date, from today. So the card's
# past is brought nearer by as much as the answer is late, Anki answers that, and the new due date is moved back. Only
# call these in a transaction, because in between the card has dates that were never true.


@dataclass(frozen=True)
class _Lateness:
    days: int  # how many of Anki's days ago the answer was given
    seconds: int  # from the end of that day to the end of today. Not a whole number of days if the clocks changed
    day_left: int  # seconds from the answer to the end of its day


def _lateness(col: Collection, answered_at_ms: int) -> _Lateness:
    day_end = _day_end(answered_at_ms, col.get_preferences().scheduling.rollover)
    seconds = col.sched.day_cutoff - day_end
    return _Lateness(round(seconds / _DAY_S), seconds, day_end - answered_at_ms // 1000)


def _day_end(at_ms: int, rollover: int) -> int:
    """When the Anki day that holds this moment ends, in seconds, as Anki worked it out at that moment."""
    # astimezone() keeps that moment's offset from UTC, as Anki does, even if the clocks change before the day ends.
    at = datetime.datetime.fromtimestamp(at_ms / 1000).astimezone()
    end = at.replace(hour=rollover, minute=0, second=0, microsecond=0)
    return int((end if end > at else end + datetime.timedelta(days=1)).timestamp())


def _answer_late(col: Collection, card: Card, record: sqlite3.Row, late: _Lateness) -> Optional[int]:
    # The deck the card is in now. For a card in a filtered deck, that's the one Anki counts, and answering moves it.
    deck_id = card.did
    studied = col._backend.counts_for_deck_today(deck_id)
    deck = col.decks.get_legacy(deck_id)
    if deck and deck["dyn"] and not deck["resched"]:
        # A cramming deck doesn't use the card's dates, and gives them back as they were.
        revlog_id = _submit(col, card, record, late)
    else:
        _bring_past_nearer(col, card, late)
        revlog_id = _submit(col, card, record, late)
        _count_due_from_answer(col, card.id, record, late)
    _uncount_today(col, deck_id, studied)
    return revlog_id


def _bring_past_nearer(col: Collection, card: Card, late: _Lateness) -> None:
    """Changes only what Anki reads to answer the card and then replaces: its last review's time and its due date."""
    if card.last_review_time is None:
        # Older versions of Anki didn't save it. This is how Anki finds it then.
        card.last_review_time = col.db.scalar(
            "select id / 1000 from revlog where cid = ? and ease between 1 and 4 and not (type = 3 and factor = 0)"
            " order by id desc limit 1",
            card.id,
        )
    if card.last_review_time is not None:
        card.last_review_time += late.seconds
    # A new card's due is its place in the queue, and Anki doesn't use that of a card in learning.
    if card.type == CARD_TYPE_REV:
        if card.odid:  # it's in a filtered deck. Anki reads the original due date, or the other if that's 0
            card.odue = card.due = (card.odue or card.due) + late.days
        else:
            card.due += late.days
    col.update_card(card, skip_undo_entry=True)


def _keep_step_past_the_days_end(col: Collection, state: SchedulingState, late: _Lateness) -> None:
    """Anki turns a learning step that lasts past the end of the day into days. Make it do so if it would have then.

    The other way round isn't possible: a step that only lasts past the end of today becomes days all the same.
    """
    step = _learning_step(state)
    if step is None or step.scheduled_secs < late.day_left:
        return
    days = (step.scheduled_secs - late.day_left) // _DAY_S + 1
    step.scheduled_secs = col.sched.day_cutoff - _now_ms() // 1000 + (days - 1) * _DAY_S


def _learning_step(state: SchedulingState):
    if state.WhichOneof("kind") == "filtered":
        if state.filtered.WhichOneof("kind") == "preview":
            return None
        normal = state.filtered.rescheduling.original_state
    else:
        normal = state.normal
    kind = normal.WhichOneof("kind")
    return {"learning": normal.learning, "relearning": normal.relearning.learning}.get(kind)


def _count_due_from_answer(col: Collection, card_id: int, record: sqlite3.Row, late: _Lateness) -> None:
    card = col.get_card(card_id)
    # As in Anki, a due this large is a time in seconds, for a learning step within the day. Otherwise it's a day.
    if card.due > 1_000_000_000:
        card.due -= card.mod - record["answered_at_ms"] // 1000  # Anki changed the card just now
    else:
        card.due -= late.days
    if card.odid:  # it's still in a filtered deck
        card.odue = card.due
    # Without an undo entry, which also clears the others: undoing the answer would bring the made-up dates back.
    col.update_card(card, skip_undo_entry=True)


def _uncount_today(col: Collection, deck_id: int, before: CountsForDeckTodayResponse) -> None:
    """Takes back what an answer from an earlier day just added to today's counts, so that it doesn't use up limits."""
    after = col._backend.counts_for_deck_today(deck_id)
    new, reviews = after.new - before.new, after.review - before.review
    if new or reviews:
        # Anki does the same to the deck's parents, as it did when it counted the answer.
        col._backend.update_stats(deck_id=deck_id, new_delta=-new, review_delta=-reviews, millisecond_delta=0)


def _find_in_revlog(col: Collection, ledger: Ledger, record: sqlite3.Row) -> Optional[int]:
    # The review's time becomes its revlog id. If that id is taken, Anki adds 1 until it finds a free one.
    start = record["answered_at_ms"]
    found = col.db.list(
        "select id from revlog where cid = ? and ease = ? and id between ? and ? order by id",
        record["card_id"],
        record["rating"],
        start,
        start + 1000,
    )
    unowned = ledger.not_owned(record["card_id"], found)
    return unowned[0] if unowned else None


def _now_ms() -> int:
    return int(time.time() * 1000)
