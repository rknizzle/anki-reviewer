"""Opening the Anki collection, one user at a time."""

import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from anki.collection import Collection
from anki.errors import DBError

from server.errors import CollectionBusy, ServerError

# Anki allows one open collection per file, so everything in this process takes turns.
_lock = threading.Lock()

# A sync with AnkiWeb can hold the collection for a while. A request is told it's busy rather than left hanging.
WAIT_S = 10


def media_dir(collection_dir: Path) -> Path:
    return collection_dir / "collection.media"


def is_panic(error: BaseException) -> bool:
    """Whether Anki's Rust code crashed. That isn't an Exception, so `except Exception` doesn't catch it."""
    return type(error).__name__ == "PanicException"


@contextmanager
def open_collection(collection_dir: Path, wait_s: Optional[float] = None, create: bool = False) -> Iterator[Collection]:
    """A freshly opened collection, always closed again.

    It must be fresh: once Anki has built its study queue in an open collection, it only accepts answers for the
    card at the top. Raises CollectionBusy if something else, such as Anki itself, has it open, or if this process
    is still using it after `wait_s`, which is WAIT_S if left out.
    """
    path = collection_dir / "collection.anki2"
    if not _lock.acquire(timeout=WAIT_S if wait_s is None else wait_s):
        raise CollectionBusy("The server is busy with the Anki collection. Try again in a minute.")
    try:
        # Collection() would make a new, empty collection here.
        if not create and not path.is_file():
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
            if is_panic(error):
                raise RuntimeError(f"Anki crashed: {error}") from error
            raise
        finally:
            col.close()
    finally:
        _lock.release()
