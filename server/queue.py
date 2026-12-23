"""Choosing the cards to study today, the way Anki itself would."""

import logging
from dataclasses import dataclass
from typing import List, Tuple

from anki import cards_pb2
from anki.collection import Collection
from anki.consts import CARD_TYPE_LRN, CARD_TYPE_NEW, CARD_TYPE_RELEARNING
from anki.scheduler.v3 import QueuedCards

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChosenCard:
    card_id: int
    steps_left: int
    fail_steps: int


def choose_cards(col: Collection, decks: List[str], limit: int) -> List[ChosenCard]:
    """Up to `limit` cards in study order, within Anki's daily limits, new cards included.

    Anki builds its study queue here, so don't answer cards in the same opening of the collection.
    """
    chosen = {}
    for queue in _queues(col, decks, limit):
        for queued in queue.cards:
            if len(chosen) < limit and queued.card.id not in chosen:
                steps_left, fail_steps = _steps(col, queued.card)
                chosen[queued.card.id] = ChosenCard(queued.card.id, steps_left, fail_steps)
    return list(chosen.values())


def count_due(col: Collection, decks: List[str]) -> int:
    """How many cards there are to study today."""
    return sum(queue.new_count + queue.learning_count + queue.review_count for queue in _queues(col, decks, 1))


def _queues(col: Collection, decks: List[str], fetch_limit: int) -> List[QueuedCards]:
    # Anki only builds the queue of the selected deck, so select each in turn and put the user's back.
    selected = col.decks.get_current_id()
    try:
        queues = []
        for deck_id in _deck_ids(col, decks):
            col.decks.set_current(deck_id)
            queues.append(col.sched.get_queued_cards(fetch_limit=fetch_limit))
        return queues
    finally:
        col.decks.set_current(selected)


def _deck_ids(col: Collection, decks: List[str]) -> List[int]:
    if not decks:
        return [deck.deck_id for deck in col.decks.deck_tree().children]
    found = {}
    for name in decks:
        deck_id = col.decks.id_for_name(name)
        if deck_id is None:
            log.warning("No deck is called %r: check decks in server_config.json", name)
        else:
            found[col.decks.name(deck_id)] = deck_id
    # A deck brings its subdecks along, under its own limits. Listed again, a subdeck could exceed them.
    return [
        deck_id
        for name, deck_id in found.items()
        if not any(name.startswith(f"{other}::") for other in found)
    ]


def _steps(col: Collection, card: cards_pb2.Card) -> Tuple[int, int]:
    """(steps_left, fail_steps) as docs/design.md defines them."""
    if card.original_deck_id:
        deck = col.decks.get_legacy(card.deck_id)
        if deck and deck.get("dyn") and not deck.get("resched"):
            # A cramming deck that doesn't reschedule: one pass sends the card home. A second would schedule it.
            return 1, 1
    config = col.decks.config_dict_for_deck_id(card.original_deck_id or card.deck_id)
    learning = max(1, len(config["new"]["delays"]))
    relearning = max(1, len(config["lapse"]["delays"]))
    if card.ctype == CARD_TYPE_NEW:
        return learning, learning
    # Older versions of Anki kept a second number in the thousands.
    remaining = max(1, card.remaining_steps % 1000)
    if card.ctype == CARD_TYPE_LRN:
        return remaining, learning
    if card.ctype == CARD_TYPE_RELEARNING:
        return remaining, relearning
    return 1, relearning
