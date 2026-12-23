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
from anki.consts import CARD_TYPE_REV, QUEUE_TYPE_REV, QUEUE_TYPE_SUSPENDED
from anki.errors import NotFoundError
from anki.scheduler.v3 import CardAnswer
from anki.scheduler_pb2 import CountsForDeckTodayResponse

from server.ankiweb import AnkiWeb
from server.collection import open_collection
from server.errors import BadRequest
from server.ledger import APPLIED, PENDING, REJECTED, SKIPPED, Ledger

log = logging.getLogger(__name__)

MAX_REVIEWS = 200
_MAX_INT64 = 2**63 - 1
_MAX_UINT32 = 2**32 - 1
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
        # The server stopped partway through this review last time. Did Anki get it?
        revlog_id = _find_in_revlog(col, ledger, record)
        if revlog_id is not None:
            # If anyone has touched the card since, its due date is no longer ours to correct.
            newer = col.db.list("select id from revlog where cid = ? and id > ?", review.card_id, revlog_id)
            if not ledger.not_owned(review.card_id, newer):
                _count_due_from_answer(col, record, revlog_id)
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
    revlog_id = _answer(col, card, record)
    if revlog_id is not None:
        _count_due_from_answer(col, record, revlog_id)
    return APPLIED, None, revlog_id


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
    card.start_timer()  # build_answer() needs it. The real time is set below.
    answer = col.sched.build_answer(
        card=card, states=col._backend.get_scheduling_states(card.id), rating=_RATINGS[record["rating"]]
    )
    answer.answered_at_millis = record["answered_at_ms"]
    answer.milliseconds_taken = min(record["time_taken_ms"], _MAX_UINT32)
    # The deck the card is in now. For a card in a filtered deck, that's the one Anki counts, and answering moves it.
    deck_id = card.did
    studied = col._backend.counts_for_deck_today(deck_id)
    before = set(col.db.list("select id from revlog where cid = ?", card.id))
    col.sched.answer_card(answer)
    if _days_late(col, record) > 0:
        _uncount_today(col, deck_id, studied)
    added = set(col.db.list("select id from revlog where cid = ?", card.id)) - before
    return max(added) if added else None


def _uncount_today(col: Collection, deck_id: int, before: CountsForDeckTodayResponse) -> None:
    """Takes back what an answer from an earlier day just added to today's counts, so that it doesn't use up limits.

    If the server stops before this, the answer stays counted until the day ends. That only means fewer cards today,
    so it isn't worth a record of its own.
    """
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


def _count_due_from_answer(col: Collection, record: sqlite3.Row, revlog_id: int) -> None:
    """Anki counts the next due date from today. Count it from the day the card was answered instead.

    This sets the due date rather than moving it, so doing it again after a crash changes nothing.
    """
    days_late = _days_late(col, record)
    if days_late <= 0:
        return
    try:
        card = col.get_card(record["card_id"])
    except NotFoundError:
        return
    if card.type != CARD_TYPE_REV or card.queue != QUEUE_TYPE_REV:
        return
    # They differ after an answer that didn't reschedule the card, in a cramming deck.
    if card.ivl != col.db.scalar("select ivl from revlog where id = ?", revlog_id):
        return
    due = col.sched.today - days_late + card.ivl
    if card.due != due:
        card.due = due
        col.update_card(card)


def _days_late(col: Collection, record: sqlite3.Row) -> int:
    """How many of Anki's days ago the card was answered."""
    return (_anki_date(col, _now_ms()) - _anki_date(col, record["answered_at_ms"])).days


def _anki_date(col: Collection, at_ms: int) -> datetime.date:
    """The date of Anki's day, which starts at the collection's rollover hour instead of midnight."""
    local = datetime.datetime.fromtimestamp(at_ms / 1000)
    rollover = col.get_preferences().scheduling.rollover
    return local.date() - datetime.timedelta(days=1 if local.hour < rollover else 0)


def _now_ms() -> int:
    return int(time.time() * 1000)
