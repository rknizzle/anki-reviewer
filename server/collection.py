"""Opening the Anki collection, one user at a time."""

import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from anki.collection import Collection
from anki.errors import DBError

from server.errors import CollectionBusy, ServerError

# Anki allows one open collection per file, so everything in this process takes turns.
_lock = threading.Lock()


def media_dir(collection_dir: Path) -> Path:
    return collection_dir / "collection.media"


@contextmanager
def open_collection(collection_dir: Path) -> Iterator[Collection]:
    """A freshly opened collection, always closed again.

    It must be fresh: once Anki has built its study queue in an open collection, it only accepts answers for the
    card at the top. Raises CollectionBusy if something else, such as Anki itself, has it open.
    """
    path = collection_dir / "collection.anki2"
    with _lock:
        # Collection() would make a new, empty collection here.
        if not path.is_file():
            raise ServerError("The server can't find its Anki collection. Check collection_dir in its settings.")
        try:
            col = Collection(str(path))
        except DBError as error:
            if "already open" in str(error):
                raise CollectionBusy("The Anki collection is open somewhere else. Close Anki and try again.") from error
            raise
        try:
            yield col
        except BaseException as error:
            # A crash in Anki's Rust code isn't an Exception, so nothing further out would catch it.
            if type(error).__name__ == "PanicException":
                raise RuntimeError(f"Anki crashed: {error}") from error
            raise
        finally:
            col.close()
