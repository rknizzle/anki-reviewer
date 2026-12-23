"""Syncing the collection with AnkiWeb.

There are two kinds of sync. A normal one merges the changes of both sides. A full one replaces one side with the
other, and Anki asks for it when they can't be merged. **The server never does a full sync**: it says that the user has
to choose. The one exception is the first-download command, which only fills a collection that has no cards.

    python -m server.ankiweb status|sync|first-download
"""

import json
import logging
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Set, Tuple, TypeVar

from anki._backend import RustBackend
from anki.collection import Collection
from anki.errors import DBError, NetworkError, SyncError, SyncErrorKind
from anki.sync_pb2 import SyncAuth, SyncCollectionResponse, SyncStatusResponse

from server.collection import is_panic, media_dir, open_collection
from server.config import CONFIG_NAME, Config, ConfigError, load_config, save_private
from server.errors import NeedsAttention, ServerError, SyncFailed

log = logging.getLogger("server.ankiweb")  # not __name__, which is __main__ when run as a command

OFF = "off"
OK = "ok"
ERROR = "error"
NEEDS_ATTENTION = "needs_attention"

BACKUPS = "handheld-backups"
KEEP_BACKUPS = 14
_BACKUP = re.compile(r"backup-\d{4}-\d\d-\d\d-\d\d\.\d\d\.\d\d\.colpkg")

IO_TIMEOUT_S = 20  # without a byte from AnkiWeb
_CHECK_MEDIA_S = 0.05

_FIRST_DOWNLOAD = "Stop the server and run: venv/bin/python -m server.ankiweb first-download"
_SAFE = "Nothing was changed. See docs/ankiweb.md on the server's computer."
_FULL_SYNCS = {
    SyncCollectionResponse.FULL_SYNC: "AnkiWeb and the server's collection can't be merged: one has to replace the "
    f"other, and only you can choose which. {_SAFE}",
    SyncCollectionResponse.FULL_UPLOAD: f"AnkiWeb has no cards, but the server's collection does. {_SAFE}",
    SyncCollectionResponse.FULL_DOWNLOAD: f"The server's collection has no cards, but AnkiWeb does. {_FIRST_DOWNLOAD}",
}

T = TypeVar("T")


class AnkiWeb:
    """Syncs if the settings say so. If not, every sync here does nothing."""

    def __init__(self, config: Config):
        self._settings = config.ankiweb
        self._dir = config.collection_dir
        self._state = (OFF, "")
        if self._settings:
            self._state = (OK, "The server hasn't synced with AnkiWeb since it started.")
        self._media_thread: Optional[threading.Thread] = None
        self._media_problem = ""
        self._secrets: Set[str] = set()  # to keep out of the log

    def status(self) -> Tuple[str, str]:
        """The state and message for /api/v1/status."""
        state, message = self._state
        return state, message or self._media_problem

    # The collection

    def sync(self, col: Collection) -> None:
        """A normal sync. Raises SyncFailed or NeedsAttention.

        Do it before Anki builds its study queue in this opening of the collection, or after the last answer.
        """
        if self._settings:
            with self._reported():
                self._back_up(col)
                _mark_unsent(col)
                self._logged_in(col, lambda auth: self._sync_collection(col, auth))

    def try_sync(self, col: Collection) -> None:
        """The same, but a problem only shows in the log and the status."""
        try:
            self.sync(col)
        except ServerError:
            pass

    def _sync_collection(self, col: Collection, auth: SyncAuth) -> None:
        output = col.sync_collection(auth, sync_media=False)
        if output.new_endpoint:
            self._save_login(auth.hkey, output.new_endpoint)
        if output.server_message:
            log.info("AnkiWeb says: %s", self._clean(output.server_message))
        # Anki has only looked so far if it wants a full sync: both sides are as they were.
        if output.required in _FULL_SYNCS:
            raise NeedsAttention(_FULL_SYNCS[output.required])
        if output.required != SyncCollectionResponse.NO_CHANGES:
            raise RuntimeError(f"unexpected answer {output.required}")

    def _back_up(self, col: Collection) -> None:
        """Once a day, before anything is synced."""
        folder = self._dir / BACKUPS
        try:
            if any(folder.glob(time.strftime("backup-%Y-%m-%d-*.colpkg"))):
                return
            folder.mkdir(mode=0o700, exist_ok=True)
            # In a folder of its own, because Anki also deletes old backups by the user's settings for Anki, and so
            # that a backup cut short doesn't count.
            with tempfile.TemporaryDirectory(dir=folder, prefix="unfinished-") as temporary:
                col.create_backup(backup_folder=temporary, force=True, wait_for_completion=True)
                made = next(Path(temporary).glob("*.colpkg"), None)
                if made is None:
                    raise RuntimeError("Anki made no backup")
                newest = folder / time.strftime("backup-%Y-%m-%d-%H.%M.%S.colpkg")
                os.replace(made, newest)
        except Exception as error:
            log.error("Couldn't back up the collection: %s", self._describe(error))
            raise SyncFailed("The server couldn't back up its collection, so it didn't sync. Its log says why.") from None
        others = sorted(p for p in folder.iterdir() if _BACKUP.fullmatch(p.name) and p != newest)
        for old in others[: -(KEEP_BACKUPS - 1)]:
            try:
                old.unlink()
            except OSError as error:
                log.warning("Couldn't delete the old backup %s: %s", old.name, error)

    # Media files

    def sync_media(self, wait_s: Optional[float]) -> None:
        """Syncs pictures and sounds, without the collection. After `wait_s` it returns and they carry on arriving.

        Only does anything if the collection's own last sync worked.
        """
        if self._state[0] != OK:
            return
        if self._media_thread is None or not self._media_thread.is_alive():
            self._media_thread = threading.Thread(target=self._run_media, name="media", daemon=True)
            self._media_thread.start()
        self._media_thread.join(wait_s)
        if self._media_thread.is_alive():
            log.warning("Media files are still syncing. Carrying on without the rest")

    def _run_media(self) -> None:
        try:
            _check_media_folder(self._dir)
            # Anki stops syncing media when it closes the collection, so this opens an empty one in memory next to the
            # real media folder. That leaves the real collection free for other requests.
            backend = RustBackend()
            backend.open_collection(
                collection_path=":memory:",
                media_folder_path=str(media_dir(self._dir)),
                media_db_path=str(_media_records(self._dir)),
            )
            try:
                saved = self._saved_login()
                if saved is None:
                    raise RuntimeError("there is no saved login")
                backend.sync_media(self._auth(*saved))
                while backend.media_sync_status().active:  # raises if it failed
                    time.sleep(_CHECK_MEDIA_S)
            finally:
                backend.close_collection(downgrade_to_schema11=False)
            self._media_problem = ""
        except BaseException as error:  # a crash in Anki's Rust code isn't an Exception
            log.warning("Media files didn't sync: %s", self._describe(error))
            self._media_problem = (
                str(error)
                if isinstance(error, ServerError)
                else "Cards are in sync with AnkiWeb, but pictures and sounds aren't. The server's log says why."
            )

    # Logging in

    def _logged_in(self, col: Collection, action: Callable[[SyncAuth], T]) -> T:
        """action(auth), after logging in if there's no login key yet or AnkiWeb no longer accepts it."""
        saved = self._saved_login()
        if saved:
            try:
                return action(self._auth(*saved))
            except SyncError as error:
                if error.kind is not SyncErrorKind.AUTH:
                    raise
                log.info("AnkiWeb no longer accepts the saved login, so logging in again")
        username, password = self._credentials()
        endpoint = self._settings.endpoint
        key = col.sync_login(username, password, endpoint or None).hkey
        self._save_login(key, "")
        return action(self._auth(key, ""))

    def _auth(self, key: str, new_endpoint: str) -> SyncAuth:
        self._secrets.add(key)
        # With no endpoint, Anki uses AnkiWeb's own.
        return SyncAuth(hkey=key, endpoint=new_endpoint or self._settings.endpoint or None, io_timeout_secs=IO_TIMEOUT_S)

    def _credentials(self) -> Tuple[str, str]:
        name = self._settings.credentials_path.name
        try:
            saved = json.loads(self._settings.credentials_path.read_text(encoding="utf-8"))
            username, password = saved["username"], saved["password"]
        except FileNotFoundError:
            raise SyncFailed(f"The server needs {name} to log in to AnkiWeb. See docs/ankiweb.md.") from None
        except (OSError, ValueError, KeyError, TypeError):
            username = password = None
        if not (isinstance(username, str) and username and isinstance(password, str) and password):
            raise SyncFailed(f'{name} must be JSON with a "username" and a "password". See docs/ankiweb.md.')
        self._secrets.update((username, password))
        return username, password

    def _saved_login(self) -> Optional[Tuple[str, str]]:
        """(login key, the address AnkiWeb moved this account to, or nothing)"""
        try:
            saved = json.loads(self._settings.login_path.read_text(encoding="utf-8"))
            key, endpoint, new_endpoint = saved["key"], saved["endpoint"], saved["new_endpoint"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        # A key from another sync server is no use here, and mustn't be sent here either.
        if endpoint != self._settings.endpoint or not (isinstance(key, str) and key and isinstance(new_endpoint, str)):
            return None
        return key, new_endpoint

    def _save_login(self, key: str, new_endpoint: str) -> None:
        save_private(
            self._settings.login_path,
            {"key": key, "endpoint": self._settings.endpoint, "new_endpoint": new_endpoint},
        )

    # Problems

    @contextmanager
    def _reported(self) -> Iterator[None]:
        """Remembers how it went for the status, and turns any problem into one the device can be told about."""
        try:
            yield
        except BaseException as error:
            if not isinstance(error, Exception) and not is_panic(error):
                raise
            problem = self._explain(error)
        else:
            self._state = (OK, "")
            return
        self._state = (NEEDS_ATTENTION if isinstance(problem, NeedsAttention) else ERROR, str(problem))
        # "from None" because Anki's own error hasn't been cleaned, and would come along to the log.
        raise problem from None

    def _explain(self, error: BaseException) -> ServerError:
        if isinstance(error, ServerError):
            log.info("Didn't sync with AnkiWeb: %s", error)
            return error
        log.warning("The sync with AnkiWeb failed: %s", self._describe(error))
        if isinstance(error, NetworkError):
            return SyncFailed("The server couldn't reach AnkiWeb. Try again later.")
        if isinstance(error, SyncError) and error.kind is SyncErrorKind.AUTH:
            return SyncFailed("AnkiWeb refused the user name or password. Check anki_credentials.json.")
        if isinstance(error, DBError):
            return SyncFailed(
                "The server can't use its Anki collection. It may be damaged, or a newer version of Anki may have "
                "changed it. The server's log says why."
            )
        return SyncFailed("The sync with AnkiWeb failed. The server's log says why.")

    def _describe(self, error: BaseException) -> str:
        return f"{type(error).__name__}: {self._clean(str(error))}"

    def _clean(self, text: str) -> str:
        """Text from Anki or AnkiWeb, without anything private."""
        for secret in tuple(self._secrets):  # a copy, because the media thread can add to it
            text = text.replace(secret, "<private>")
        return " ".join(re.sub(r"[^\s<>()]+@[^\s<>()]+", "<private>", text).split())

    # The commands

    def check(self) -> str:
        """What a sync would do, as far as Anki can tell without starting one. Changes nothing on either side."""
        with self._reported(), open_collection(self._dir) as col:
            if not col.card_count():
                raise NeedsAttention(f"The server's collection has no cards. {_FIRST_DOWNLOAD}")

            def ask(auth: SyncAuth) -> int:
                output = col.sync_status(auth)
                if output.new_endpoint:
                    self._save_login(auth.hkey, output.new_endpoint)
                return output.required

            required = self._logged_in(col, ask)
            if required == SyncStatusResponse.FULL_SYNC:
                raise NeedsAttention(_FULL_SYNCS[SyncCollectionResponse.FULL_SYNC])
            if required == SyncStatusResponse.NO_CHANGES:
                return "Everything is in sync."
            return "There are changes to sync. If they can't be merged, sync will say so and change nothing."

    def sync_now(self) -> str:
        with self._reported(), open_collection(self._dir) as col:
            self.sync(col)
        self._sync_all_media()
        return "Synced."

    def first_download(self) -> str:
        """Fills a missing or empty collection from AnkiWeb. The only full sync there is, and it only goes this way."""
        with self._reported():
            if (self._dir / "collection.anki2").exists():
                with open_collection(self._dir) as col:
                    _refuse_if_used(col)
            with tempfile.TemporaryDirectory() as temporary:
                self._find_account(Path(temporary))
            self._dir.mkdir(parents=True, exist_ok=True)
            with open_collection(self._dir, create=True) as col:
                # Again, now that nothing else can have it open until the download has replaced it.
                _refuse_if_used(col)
                auth = self._auth(*self._saved_login())
                col.close_for_full_sync()
                try:
                    col.full_upload_or_download(auth=auth, server_usn=None, upload=False)
                finally:
                    col.reopen(after_full_sync=True)  # Anki has it open again, whether that worked or not
                cards = col.card_count()
        self._sync_all_media()
        return f"Downloaded {cards} cards."

    def _sync_all_media(self) -> None:
        self.sync_media(None)
        if self._media_problem:
            raise SyncFailed(self._media_problem)

    def _find_account(self, folder: Path) -> None:
        """Logs in and checks that AnkiWeb has cards, using a new collection that has never been synced.

        The real one won't do. If it's empty because its cards were deleted, syncing would delete them on AnkiWeb too.
        """
        col = Collection(str(folder / "collection.anki2"))
        try:
            self._logged_in(col, lambda auth: self._sync_collection(col, auth))
        except NeedsAttention as answer:
            if str(answer) != _FULL_SYNCS[SyncCollectionResponse.FULL_DOWNLOAD]:
                raise
        else:
            raise SyncFailed("AnkiWeb has no cards for this account, so there is nothing to download.")
        finally:
            col.close()


def _mark_unsent(col: Collection) -> None:
    """Makes sure that Anki sees there is something to send.

    Anki compares only the times, in milliseconds, at which each side last changed. An answer given in the very
    millisecond a sync ended leaves the time as it was, and later syncs find "no changes" and don't send it.
    """
    modified, synced = col.db.first("select mod, ls from col")
    unsent = "select exists(select 1 from revlog where usn = -1) or exists(select 1 from cards where usn = -1)"
    if modified == synced and col.db.scalar(unsent):
        col.db.execute("update col set mod = mod + 1")


def _refuse_if_used(col: Collection) -> None:
    if col.card_count() or col.note_count():
        raise ServerError("The server's collection already has cards, so nothing was downloaded. See docs/ankiweb.md.")


def _media_records(collection_dir: Path) -> Path:
    return collection_dir / "collection.media.db2"


def _check_media_folder(collection_dir: Path) -> None:
    """Anki takes a missing file for a deleted one, and deletes it on AnkiWeb and every other device too.

    So if the whole folder has gone, such as when only part of a collection was copied here, don't sync it.
    """
    if any(not entry.name.startswith(".") for entry in _entries(media_dir(collection_dir))):
        return
    records = _media_records(collection_dir)
    if not records.exists():
        return
    db = sqlite3.connect(str(records))
    try:
        known = db.execute("select exists(select 1 from media where csum is not null)").fetchone()[0]
    finally:
        db.close()
    if known:
        raise SyncFailed("The server's collection.media folder is empty, but it used to have files. See docs/ankiweb.md.")


def _entries(folder: Path) -> List[Path]:
    return list(folder.iterdir()) if folder.is_dir() else []


COMMANDS = {"status": AnkiWeb.check, "sync": AnkiWeb.sync_now, "first-download": AnkiWeb.first_download}


def main(arguments: List[str], base_dir: Path) -> int:
    if len(arguments) != 1 or arguments[0] not in COMMANDS:
        print(f"Usage: python -m server.ankiweb {'|'.join(COMMANDS)}", file=sys.stderr)
        return 2
    try:
        config = load_config(base_dir)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Can't read or save {CONFIG_NAME}: {error.strerror}.", file=sys.stderr)
        return 1
    if not config.ankiweb:
        print('AnkiWeb sync is off. Turn it on with "ankiweb": true in server_config.json.', file=sys.stderr)
        return 1
    ankiweb = AnkiWeb(config)
    finished = []  # only what gets to the end counts as success

    def run() -> None:
        try:
            print(COMMANDS[arguments[0]](ankiweb))
            finished.append(True)
        except ServerError as error:
            print(error, file=sys.stderr)
        except BaseException as error:  # a crash in Anki's Rust code isn't an Exception
            log.error("The command failed: %s", ankiweb._describe(error))
            print("Something went wrong, so this may not have finished. The message above says why.", file=sys.stderr)

    # Not on the main thread, where Anki prints a stack trace for anything that takes more than a moment.
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join()
    return 0 if finished else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    sys.exit(main(sys.argv[1:], Path(__file__).resolve().parent.parent))
