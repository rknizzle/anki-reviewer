"""The server's own records, in handheld.sqlite3 next to the collection.

They make each review count once: every review the device sends gets a row before Anki is touched, and the row says
what became of it. Rows are never deleted. Only use a Ledger while the collection is open: that is what stops two
uploads from handling the same review at once.
"""

import sqlite3
from pathlib import Path
from typing import Dict, List, Optional, Set

PENDING = "pending"
APPLIED = "applied"
SKIPPED = "skipped"
REJECTED = "rejected"

_SCHEMA = """
create table if not exists reviews (
    review_id text primary key,
    device_id text not null,
    bundle_id text not null,
    card_id integer not null,
    rating integer not null,
    answered_at_ms integer not null,         -- the time given to Anki
    device_answered_at_ms integer not null,  -- the time the device sent
    time_exact integer not null,
    time_taken_ms integer not null,
    received_at_ms integer not null,
    state text not null,
    reason text,
    revlog_id integer
);
create index if not exists reviews_card on reviews (card_id);
create table if not exists bundles (
    bundle_id text primary key,
    created_at_ms integer not null
);
create table if not exists bundle_cards (
    bundle_id text not null,
    card_id integer not null,
    last_revlog_id integer not null,         -- the card's newest review when the bundle was made, or 0
    primary key (bundle_id, card_id)
);
"""


class Ledger:
    def __init__(self, collection_dir: Path):
        self._db = sqlite3.connect(str(collection_dir / "handheld.sqlite3"))
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, *_exc) -> None:
        self._db.close()

    def add_bundle(self, bundle_id: str, created_at_ms: int, last_revlog_ids: Dict[int, int]) -> None:
        with self._db:
            self._db.execute("insert into bundles values (?, ?)", (bundle_id, created_at_ms))
            self._db.executemany(
                "insert into bundle_cards values (?, ?, ?)",
                [(bundle_id, card_id, last) for card_id, last in last_revlog_ids.items()],
            )

    def bundle_card(self, bundle_id: str, card_id: int) -> Optional[sqlite3.Row]:
        """created_at_ms and last_revlog_id, or None if that card wasn't in that bundle."""
        return self._db.execute(
            "select created_at_ms, last_revlog_id from bundle_cards join bundles using (bundle_id)"
            " where bundle_id = ? and card_id = ?",
            (bundle_id, card_id),
        ).fetchone()

    def review(self, review_id: str) -> Optional[sqlite3.Row]:
        return self._db.execute("select * from reviews where review_id = ?", (review_id,)).fetchone()

    def add_pending(self, **columns) -> None:
        columns["state"] = PENDING
        names = ", ".join(columns)
        values = ", ".join(f":{name}" for name in columns)
        with self._db:
            self._db.execute(f"insert into reviews ({names}) values ({values})", columns)

    def finish(self, review_id: str, state: str, reason: Optional[str], revlog_id: Optional[int]) -> None:
        with self._db:
            self._db.execute(
                "update reviews set state = ?, reason = ?, revlog_id = ? where review_id = ?",
                (state, reason, revlog_id, review_id),
            )

    def not_owned(self, card_id: int, revlog_ids: List[int]) -> List[int]:
        """Those of a card's revlog ids that didn't come from the device, in the same order."""
        owned: Set[int] = {
            row["revlog_id"]
            for row in self._db.execute("select revlog_id from reviews where card_id = ?", (card_id,))
        }
        return [revlog_id for revlog_id in revlog_ids if revlog_id not in owned]
